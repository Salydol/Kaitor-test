"""Thin client for the Keitaro Admin API v1."""
import time
from typing import Any

import httpx

from .config import settings


class KeitaroError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class KeitaroClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None):
        self._http = httpx.Client(
            base_url=(base_url or settings.keitaro_url).rstrip("/"),
            headers={"Api-Key": api_key or settings.keitaro_api_key},
            timeout=20,
        )

    def _req(self, method: str, path: str, **kw) -> Any:
        try:
            r = self._http.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise KeitaroError(502, f"Keitaro недоступен: {e}") from e
        if r.status_code >= 400:
            try:
                body = r.json()
                msg = (body.get("error") or body.get("message") or r.text) if isinstance(body, dict) else r.text
                msg = msg if isinstance(msg, str) else str(msg)
            except ValueError:
                msg = r.text
            raise KeitaroError(r.status_code, f"Keitaro {method} {path}: {msg}")
        return r.json() if r.content else None

    # campaigns
    def list_campaigns(self, offset: int = 0, limit: int = 100):
        return self._req("GET", "/campaigns", params={"offset": offset, "limit": limit})

    def get_campaign(self, cid: int):
        return self._req("GET", f"/campaigns/{cid}")

    def create_campaign(self, data: dict):
        return self._req("POST", "/campaigns", json=data)

    def delete_campaign(self, cid: int):
        return self._req("DELETE", f"/campaigns/{cid}")

    # streams
    def campaign_streams(self, cid: int):
        return self._req("GET", f"/campaigns/{cid}/streams")

    def create_stream(self, data: dict):
        return self._req("POST", "/streams", json=data)

    def update_stream(self, sid: int, data: dict):
        return self._req("PUT", f"/streams/{sid}", json=data)

    # catalogs (read-only)
    def offers(self):
        return self._req("GET", "/offers")

    def offer(self, oid: int):
        return self._req("GET", f"/offers/{oid}")


_OFFER_TTL = 300
_offer_cache: dict = {"at": 0.0, "items": []}


def cached_offers(client: KeitaroClient) -> list[dict]:
    """The offer catalog is small and read-only: keep one copy for autocomplete
    instead of hitting Keitaro on every keystroke."""
    if not _offer_cache["items"] or time.time() - _offer_cache["at"] > _OFFER_TTL:
        _offer_cache["items"] = [
            {"id": o["id"], "name": o["name"], "country": o.get("country") or [], "state": o.get("state")}
            for o in client.offers()
        ]
        _offer_cache["at"] = time.time()
    return _offer_cache["items"]


def offer_names(client: KeitaroClient) -> dict[int, str]:
    return {o["id"]: o["name"] for o in cached_offers(client)}
