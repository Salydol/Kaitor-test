"""Editor scenarios from the task video, against an in-memory fake Keitaro."""
import copy

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import services as svc
from app.db import Base
from app.keitaro import _offer_cache


class FakeKT:
    def __init__(self):
        self.campaigns, self.streams, self.next = {}, {}, 100
        self.offers_list = [{"id": i, "name": f"Offer {i}"} for i in range(1, 8)]
        self.calls = []

    def _id(self):
        self.next += 1
        return self.next

    def offers(self):
        return self.offers_list

    def create_campaign(self, d):
        cid = self._id()
        self.campaigns[cid] = {**d, "id": cid, "domain": "https://kt.test/", "group": "FORTESTS", "state": "active"}
        return self.campaigns[cid]

    def get_campaign(self, cid):
        return self.campaigns[cid]

    def delete_campaign(self, cid):
        self.campaigns.pop(cid)

    def create_stream(self, d):
        sid = self._id()
        self.streams[sid] = {"offers": [], "filters": [], **d, "id": sid}
        self.calls.append(("create_stream", d))
        return self.streams[sid]

    def campaign_streams(self, cid):
        return copy.deepcopy([s for s in self.streams.values() if s["campaign_id"] == cid])

    def update_stream(self, sid, d):
        self.calls.append(("update_stream", d))
        self.streams[sid].update(copy.deepcopy(d))


@pytest.fixture
def env():
    _offer_cache["items"] = []
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    kt = FakeKT()
    camp = svc.create_campaign(db, kt, "Test", "au, ro", 1)
    offer_stream = next(s for s in camp.streams if s.has_offers)
    yield db, kt, camp, offer_stream


def shares(s):
    return {o.offer_id: (o.share, o.status) for o in s.offers}


def test_create_campaign_streams(env):
    db, kt, camp, s = env
    geo, offers = [d for n, d in kt.calls if n == "create_stream"]
    assert geo["filters"] == [{"name": "country", "mode": "accept", "payload": ["AU", "RO"]}]
    assert geo["action_payload"] == "https://google.com" and geo["position"] == 1
    assert offers["offers"] == [{"offer_id": 1, "share": 100, "state": "active"}]
    assert camp.geo == ["AU", "RO"]
    bare = next(x for x in camp.streams if not x.has_offers)
    assert bare.offers == []


def test_invalid_geo_rejected(env):
    db, kt, *_ = env
    with pytest.raises(svc.ServiceError):
        svc.create_campaign(db, kt, "x", "AUS", 1)
    with pytest.raises(svc.ServiceError):
        svc.create_campaign(db, kt, "x", "au, ZZ", 1)


def test_geo_separators():
    assert svc.parse_geo("mx ro;AU, au") == ["MX", "RO", "AU"]


def test_add_then_cancel(env):
    db, kt, _, s = env
    svc.add_offer(db, kt, s.id, 2)
    assert shares(s) == {1: (50, "active"), 2: (50, "active")}
    assert svc.is_dirty(s)
    svc.cancel(db, s.id)
    assert shares(s) == {1: (100, "active")} and not svc.is_dirty(s)


def test_add_push(env):
    db, kt, _, s = env
    for o in (2, 3, 4):
        svc.add_offer(db, kt, s.id, o)
    assert {v[0] for v in shares(s).values()} == {25}
    svc.push(db, kt, s.id)
    assert not svc.is_dirty(s)
    assert [o["share"] for o in kt.streams[s.kt_id]["offers"]] == [25, 25, 25, 25]


def test_remove_archive_bring_back(env):
    db, kt, _, s = env
    svc.add_offer(db, kt, s.id, 2)
    svc.push(db, kt, s.id)
    svc.remove_offer(db, s.id, 2)
    assert shares(s) == {1: (100, "active"), 2: (0, "removed")} and svc.is_dirty(s)
    svc.push(db, kt, s.id)
    assert [o["offer_id"] for o in kt.streams[s.kt_id]["offers"]] == [1]
    assert shares(s)[2] == (0, "removed")  # kept in archive
    svc.bring_back(db, s.id, 2)
    svc.push(db, kt, s.id)
    assert sorted(o["offer_id"] for o in kt.streams[s.kt_id]["offers"]) == [1, 2]


def test_removed_in_keitaro_becomes_removed_on_fetch(env):
    db, kt, camp, s = env
    for o in (2, 3):
        svc.add_offer(db, kt, s.id, o)
    svc.push(db, kt, s.id)
    kt.streams[s.kt_id]["offers"] = [o for o in kt.streams[s.kt_id]["offers"] if o["offer_id"] == 1]
    svc.sync_streams(db, kt, camp)
    st = shares(s)
    assert st[2] == (0, "removed") and st[3] == (0, "removed") and st[1][1] == "active"


def test_pinned_weight_survives(env):
    db, kt, _, s = env
    for o in (2, 3, 4):
        svc.add_offer(db, kt, s.id, o)
    svc.set_pin(db, s.id, 1, True, None)  # pin current 25%
    svc.remove_offer(db, s.id, 4)
    assert shares(s)[1] == (25, "active")
    assert shares(s)[2][0] + shares(s)[3][0] == 75
    svc.bring_back(db, s.id, 4)
    assert shares(s)[1] == (25, "active") and sum(v[0] for v in shares(s).values()) == 100


def test_pin_overflow_rolls_back(env):
    db, kt, _, s = env
    svc.add_offer(db, kt, s.id, 2)
    svc.add_offer(db, kt, s.id, 3)
    svc.set_pin(db, s.id, 1, True, 60)
    with pytest.raises(svc.ServiceError):
        svc.set_pin(db, s.id, 2, True, 50)
    db.refresh(s)
    assert not next(o for o in s.offers if o.offer_id == 2).pinned


def test_fetch_drops_unpublished_additions(env):
    db, kt, camp, s = env
    svc.add_offer(db, kt, s.id, 2)
    svc.sync_streams(db, kt, camp)
    assert shares(s) == {1: (100, "active")}  # never published -> not archived


def test_push_without_offers_rejected(env):
    db, kt, _, s = env
    svc.remove_offer(db, s.id, 1)
    with pytest.raises(svc.ServiceError):
        svc.push(db, kt, s.id)
    assert kt.streams[s.kt_id]["offers"][0]["offer_id"] == 1  # nothing sent


def test_empty_landings_stream_stays_editable(env):
    db, kt, camp, s = env
    kt.streams[s.kt_id]["offers"] = []
    svc.sync_streams(db, kt, camp)
    assert s.has_offers
    svc.bring_back(db, s.id, 1)
    assert shares(s) == {1: (100, "active")}


def test_deleted_campaign_fetch_404(env):
    db, kt, camp, _ = env
    kt.campaigns[camp.kt_id]["state"] = "deleted"
    with pytest.raises(svc.ServiceError) as e:
        svc.sync_streams(db, kt, camp)
    assert e.value.status == 404
