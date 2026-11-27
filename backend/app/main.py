from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import services as svc
from .config import settings
from .countries import COUNTRIES
from .db import Base, engine, get_db
from .keitaro import KeitaroClient, KeitaroError, cached_offers
from .models import ACTIVE, Campaign, Stream

Base.metadata.create_all(engine)

app = FastAPI(title="Keitaro wrapper")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])

_kt = KeitaroClient()


def get_kt() -> KeitaroClient:
    return _kt


@app.exception_handler(svc.ServiceError)
def _service_error(_: Request, e: svc.ServiceError):
    return JSONResponse({"detail": e.message}, status_code=e.status)


@app.exception_handler(KeitaroError)
def _kt_error(_: Request, e: KeitaroError):
    # 404 from Keitaro is a real "not found"; auth/other 4xx and 5xx are upstream problems, not the caller's
    status = 404 if e.status == 404 else 400 if e.status in (400, 422) else 502
    return JSONResponse({"detail": e.message}, status_code=status)


# ---------- schemas ----------


class CampaignCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    geo: list[str] | str
    offer_id: int


class AddOffer(BaseModel):
    offer_id: int


class PinBody(BaseModel):
    pinned: bool
    share: int | None = None


def stream_out(s: Stream) -> dict:
    return {
        "id": s.id, "kt_id": s.kt_id, "name": s.name, "position": s.position, "state": s.state,
        "has_offers": s.has_offers, "dirty": svc.is_dirty(s),
        "offers": [
            {"offer_id": o.offer_id, "name": o.offer_name, "share": o.share, "pinned": o.pinned,
             "status": o.status, "unpublished": o.published_status is None, "changed": svc.offer_changed(s, o)}
            for o in sorted(s.offers, key=lambda o: (o.status != ACTIVE, o.id or 0))
        ],
    }


def campaign_out(c: Campaign) -> dict:
    return {
        "id": c.id, "kt_id": c.kt_id, "name": c.name, "alias": c.alias, "domain": c.domain,
        "group": c.group, "geo": c.geo, "url": f"{c.domain.rstrip('/')}/{c.alias}" if c.domain else "",
        "kt_link": f"{settings.keitaro_admin_url}{c.kt_id}",
        "synced_at": c.synced_at.isoformat() + "Z" if c.synced_at else None,
        "streams": [stream_out(s) for s in sorted(c.streams, key=lambda s: s.position)],
    }


# ---------- part 1 ----------


@app.post("/api/campaigns", status_code=201)
def create_campaign(body: CampaignCreate, db: Session = Depends(get_db), kt: KeitaroClient = Depends(get_kt)):
    return campaign_out(svc.create_campaign(db, kt, body.name, body.geo, body.offer_id))


@app.get("/api/campaigns")
def list_campaigns(db: Session = Depends(get_db), kt: KeitaroClient = Depends(get_kt)):
    dirty = svc.dirty_campaign_ids(db)
    return [
        {"kt_id": c["id"], "name": c["name"], "alias": c.get("alias"), "state": c.get("state"),
         "group": c.get("group"), "domain": c.get("domain"), "created_at": c.get("created_at"),
         "has_drafts": c["id"] in dirty}
        for c in kt.list_campaigns() if c.get("state") != "deleted"
    ]


@app.get("/api/offers")
def search_offers(q: str = Query("", max_length=100), limit: int = Query(15, le=50), kt: KeitaroClient = Depends(get_kt)):
    q = q.strip().lower()
    items = cached_offers(kt)
    if q:
        items = [o for o in items if q in o["name"].lower() or q == str(o["id"])]
    return items[:limit]


@app.get("/api/countries")
def countries():
    return sorted(COUNTRIES)


# ---------- part 2: editor ----------


@app.get("/api/campaigns/{kt_id}")
def get_campaign(kt_id: int, db: Session = Depends(get_db), kt: KeitaroClient = Depends(get_kt)):
    return campaign_out(svc.get_campaign(db, kt, kt_id))


@app.post("/api/campaigns/{kt_id}/fetch")
def fetch_streams(kt_id: int, db: Session = Depends(get_db), kt: KeitaroClient = Depends(get_kt)):
    c = svc.get_campaign(db, kt, kt_id)
    return campaign_out(svc.sync_streams(db, kt, c))


@app.post("/api/streams/{sid}/offers")
def add_offer(sid: int, body: AddOffer, db: Session = Depends(get_db), kt: KeitaroClient = Depends(get_kt)):
    return stream_out(svc.add_offer(db, kt, sid, body.offer_id))


@app.delete("/api/streams/{sid}/offers/{offer_id}")
def remove_offer(sid: int, offer_id: int, db: Session = Depends(get_db)):
    return stream_out(svc.remove_offer(db, sid, offer_id))


@app.post("/api/streams/{sid}/offers/{offer_id}/restore")
def bring_back(sid: int, offer_id: int, db: Session = Depends(get_db)):
    return stream_out(svc.bring_back(db, sid, offer_id))


@app.put("/api/streams/{sid}/offers/{offer_id}/pin")
def pin(sid: int, offer_id: int, body: PinBody, db: Session = Depends(get_db)):
    return stream_out(svc.set_pin(db, sid, offer_id, body.pinned, body.share))


@app.post("/api/streams/{sid}/push")
def push(sid: int, db: Session = Depends(get_db), kt: KeitaroClient = Depends(get_kt)):
    return stream_out(svc.push(db, kt, sid))


@app.post("/api/streams/{sid}/cancel")
def cancel(sid: int, db: Session = Depends(get_db)):
    return stream_out(svc.cancel(db, sid))
