import re
import secrets
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .countries import COUNTRIES
from .keitaro import KeitaroClient, KeitaroError, offer_names
from .models import ACTIVE, REMOVED, Campaign, Stream, StreamOffer
from .weights import Item, WeightError, rebalance


class ServiceError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


GEO_SPLIT = re.compile(r"[\s,;]+")


def parse_geo(raw: list[str] | str) -> list[str]:
    """Accepts 'MX, AU;ro de' or a list; returns unique upper-case ISO 3166-1 alpha-2 codes."""
    parts = [raw] if isinstance(raw, str) else raw
    codes: list[str] = []
    for c in (x.upper() for p in parts for x in GEO_SPLIT.split(p) if x):
        if c not in COUNTRIES:
            raise ServiceError(422, f"Неизвестный код страны: {c} (нужен ISO-код из 2 букв, например AU)")
        if c not in codes:
            codes.append(c)
    if not codes:
        raise ServiceError(422, "Укажите хотя бы одну страну")
    return codes


# ---------- part 1: create campaign ----------

def create_campaign(db: Session, kt: KeitaroClient, name: str, geo, offer_id: int) -> Campaign:
    name = name.strip()
    if not name:
        raise ServiceError(422, "Название кампании обязательно")
    codes = parse_geo(geo)
    if offer_id not in offer_names(kt):
        raise ServiceError(422, f"Оффер {offer_id} не найден в Keitaro")

    camp = kt.create_campaign({
        "name": name,
        "alias": secrets.token_hex(4),
        "type": "position",
        "domain_id": settings.default_domain_id,
        "group_id": settings.default_group_id,
        "traffic_source_id": settings.default_traffic_source_id,
        "cost_type": "CPC",
        "cost_auto": True,
        "state": "active",
    })
    try:
        kt.create_stream({
            "campaign_id": camp["id"], "name": f"Geo {','.join(codes)} → Google", "position": 1,
            "type": "regular", "schema": "redirect", "action_type": "http",
            "action_payload": settings.google_url,
            "filters": [{"name": "country", "mode": "accept", "payload": codes}],
        })
        kt.create_stream({
            "campaign_id": camp["id"], "name": "Offers", "position": 2,
            "type": "default", "schema": "landings",
            "offers": [{"offer_id": offer_id, "share": 100, "state": "active"}],
        })
    except KeitaroError:
        # don't leave a half-built campaign in the tracker
        try:
            kt.delete_campaign(camp["id"])
        except KeitaroError:
            pass
        raise

    local = _upsert_campaign(db, camp)
    local.geo = codes
    local.created_here = True
    db.commit()
    return sync_streams(db, kt, local, campaign_data=camp)


# ---------- part 2: editor ----------

def _upsert_campaign(db: Session, data: dict) -> Campaign:
    c = db.scalar(select(Campaign).where(Campaign.kt_id == data["id"]))
    if c is None:
        c = Campaign(kt_id=data["id"])
        db.add(c)
    c.name = data.get("name", "")
    c.alias = data.get("alias", "")
    c.domain = data.get("domain") or ""
    c.group = data.get("group") or ""
    db.flush()
    return c


def get_campaign(db: Session, kt: KeitaroClient, kt_id: int) -> Campaign:
    """Open a campaign in the editor; first open imports it from Keitaro."""
    c = db.scalar(select(Campaign).where(Campaign.kt_id == kt_id))
    if c is None or c.synced_at is None:
        try:
            data = kt.get_campaign(kt_id)
        except KeitaroError as e:
            if e.status == 404:
                raise ServiceError(404, f"Кампания #{kt_id} не найдена в Keitaro") from e
            raise
        if data.get("state") == "deleted":
            raise ServiceError(404, "Кампания удалена в Keitaro")
        c = _upsert_campaign(db, data)
        db.commit()
        c = sync_streams(db, kt, c, campaign_data=data)
    return c


def sync_streams(db: Session, kt: KeitaroClient, camp: Campaign, campaign_data: dict | None = None) -> Campaign:
    """'Fetch streams from KT'. Keitaro is the source of truth, unpublished local edits are dropped.
    Offers we knew about that are gone from Keitaro become 'removed' (archived, can be brought back).
    Streams without offers are kept as bare rows: we don't parse their filters or actions."""
    data = campaign_data or kt.get_campaign(camp.kt_id)
    if data.get("state") == "deleted":
        raise ServiceError(404, "Кампания удалена в Keitaro")
    camp = _upsert_campaign(db, data)
    names = offer_names(kt)
    seen = set()
    for rs in kt.campaign_streams(camp.kt_id):
        seen.add(rs["id"])
        s = db.scalar(select(Stream).where(Stream.kt_id == rs["id"]))
        if s is None:
            s = Stream(kt_id=rs["id"], name=rs["name"])
            camp.streams.append(s)
        s.name, s.position, s.state = rs["name"], rs.get("position", 0), rs.get("state", "active")
        remote_offers = {o["offer_id"]: int(o.get("share") or 0) for o in rs.get("offers") or []}
        local = {o.offer_id: o for o in s.offers}
        for oid, share in remote_offers.items():
            o = local.get(oid)
            if o is None:
                o = StreamOffer(offer_id=oid)
                s.offers.append(o)
            o.offer_name = names.get(oid, o.offer_name or f"Offer {oid}")
            o.status, o.share = ACTIVE, share
        for oid, o in local.items():
            if oid in remote_offers:
                continue
            if o.published_status is None:
                # added locally and never published: Keitaro never knew it, so drop it like Cancel does
                s.offers.remove(o)
            else:
                o.status, o.share, o.pinned = REMOVED, 0, False
        # an offers stream (schema "landings") stays editable even if all its offers are gone
        s.has_offers = bool(s.offers) or rs.get("schema") == "landings"
        _snapshot(s)
    for s in list(camp.streams):
        if s.kt_id not in seen:
            camp.streams.remove(s)
    camp.synced_at = datetime.now(UTC).replace(tzinfo=None)
    db.commit()
    db.refresh(camp)
    return camp


def _snapshot(s: Stream) -> None:
    s.published = {str(o.offer_id): o.share for o in s.offers if o.status == ACTIVE}
    for o in s.offers:
        o.published_status, o.published_pinned = o.status, o.pinned


def is_dirty(s: Stream) -> bool:
    current = {str(o.offer_id): o.share for o in s.offers if o.status == ACTIVE}
    return current != (s.published or {})


def offer_changed(s: Stream, o: StreamOffer) -> bool:
    """True when this offer differs from what is published in Keitaro (for per-row highlighting)."""
    pub = (s.published or {}).get(str(o.offer_id))
    if o.status == ACTIVE:
        return pub != o.share
    return pub is not None


def dirty_campaign_ids(db: Session) -> set[int]:
    return {s.campaign.kt_id for s in db.scalars(select(Stream)) if s.has_offers and is_dirty(s)}


def _rebalance(s: Stream) -> None:
    try:
        shares = rebalance([Item(o.offer_id, o.share, o.pinned, o.status == ACTIVE) for o in s.offers])
    except WeightError as e:
        raise ServiceError(422, str(e)) from e
    for o in s.offers:
        o.share = shares[o.offer_id]


def _get_stream(db: Session, sid: int) -> Stream:
    s = db.get(Stream, sid)
    if s is None:
        raise ServiceError(404, "Поток не найден")
    return s


def _get_offer(s: Stream, offer_id: int) -> StreamOffer:
    for o in s.offers:
        if o.offer_id == offer_id:
            return o
    raise ServiceError(404, "Оффер не привязан к потоку")


def _apply(db: Session, s: Stream, change) -> Stream:
    """Run a local edit + rebalance atomically: on a weight error nothing is saved."""
    try:
        change()
        _rebalance(s)
    except ServiceError:
        db.rollback()
        raise
    db.commit()
    return s


def add_offer(db: Session, kt: KeitaroClient, sid: int, offer_id: int) -> Stream:
    s = _get_stream(db, sid)
    if not s.has_offers:
        raise ServiceError(422, "В этот поток нельзя добавлять офферы")
    names = offer_names(kt)
    if offer_id not in names:
        raise ServiceError(422, f"Оффер {offer_id} не найден в Keitaro")
    existing = next((o for o in s.offers if o.offer_id == offer_id), None)
    if existing and existing.status == ACTIVE:
        raise ServiceError(409, "Оффер уже есть в потоке")

    def change():
        if existing:  # adding an archived offer is the same as bringing it back
            existing.status = ACTIVE
        else:
            s.offers.append(StreamOffer(offer_id=offer_id, offer_name=names[offer_id],
                                        status=ACTIVE, share=0, published_status=None))
    return _apply(db, s, change)


def remove_offer(db: Session, sid: int, offer_id: int) -> Stream:
    s = _get_stream(db, sid)
    o = _get_offer(s, offer_id)
    if o.status != ACTIVE:
        raise ServiceError(409, "Оффер уже удалён")

    def change():
        o.status, o.pinned, o.share = REMOVED, False, 0
    return _apply(db, s, change)


def bring_back(db: Session, sid: int, offer_id: int) -> Stream:
    s = _get_stream(db, sid)
    o = _get_offer(s, offer_id)
    if o.status != REMOVED:
        raise ServiceError(409, "Оффер не удалён")

    def change():
        o.status = ACTIVE
    return _apply(db, s, change)


def set_pin(db: Session, sid: int, offer_id: int, pinned: bool, share: int | None) -> Stream:
    s = _get_stream(db, sid)
    o = _get_offer(s, offer_id)
    if o.status != ACTIVE:
        raise ServiceError(409, "Закрепить можно только активный оффер")
    if share is not None and not 0 <= share <= 100:
        raise ServiceError(422, "Доля должна быть от 0 до 100")

    def change():
        if share is not None:
            o.share = share
        o.pinned = pinned
    return _apply(db, s, change)


def push(db: Session, kt: KeitaroClient, sid: int) -> Stream:
    s = _get_stream(db, sid)
    payload = [{"offer_id": o.offer_id, "share": o.share, "state": "active"}
               for o in s.offers if o.status == ACTIVE]
    if not payload:
        raise ServiceError(422, "Нельзя опубликовать поток без офферов: трафику некуда будет идти")
    if sum(o["share"] for o in payload) != 100:
        raise ServiceError(422, "Сумма долей должна быть 100%")
    kt.update_stream(s.kt_id, {"offers": payload})
    # an offer added and removed again before it was ever published leaves no trace
    for o in list(s.offers):
        if o.status == REMOVED and o.published_status is None:
            s.offers.remove(o)
    _snapshot(s)
    s.campaign.synced_at = datetime.now(UTC).replace(tzinfo=None)
    db.commit()
    return s


def cancel(db: Session, sid: int) -> Stream:
    """Roll back to the last published state: new bindings are deleted, the rest restored."""
    s = _get_stream(db, sid)
    pub = s.published or {}
    for o in list(s.offers):
        if o.published_status is None:
            s.offers.remove(o)
            continue
        o.status, o.pinned = o.published_status, o.published_pinned
        o.share = pub.get(str(o.offer_id), 0)
    db.commit()
    return s
