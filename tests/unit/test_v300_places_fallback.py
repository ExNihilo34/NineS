"""NineS 3.0.0: a place search survives slow and broken OpenStreetMap servers."""
from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from services import location
from services.location import LocationService

OK = {"elements": [{"lat": 47.61, "lon": -122.33, "tags": {"name": "Real Cafe", "amenity": "cafe"}}]}


def service(handler):
    s = LocationService.__new__(LocationService)
    s.__init__(*([""] if LocationService.__init__.__code__.co_argcount > 1 else []))
    s._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return s


def search(s, **kw):
    return asyncio.run(s._overpass_nearby_search(47.61, -122.33, "cafe", 800, 5, **kw))


def test_a_hanging_server_does_not_hold_up_the_answer(monkeypatch):
    monkeypatch.setattr(location, "OVERPASS_HEAD_START", 0.05)

    async def handler(request):
        if request.url.host == "overpass-api.de":
            await asyncio.sleep(5)
        return httpx.Response(200, json=OK)
    started = time.perf_counter()
    assert [p.name for p in search(service(handler))] == ["Real Cafe"]
    assert time.perf_counter() - started < 2


def test_when_all_are_down_photon_answers():
    def handler(request):
        if request.url.host == "photon.komoot.io":
            assert "amenity:cafe" in request.url.params.get_list("osm_tag")
            return httpx.Response(200, json={"features": [
                {"properties": {"name": "Photon Cafe", "osm_key": "amenity", "osm_value": "cafe", "street": "Pine St", "housenumber": "5"},
                 "geometry": {"coordinates": [-122.331, 47.611]}},
                {"properties": {"osm_key": "amenity", "osm_value": "cafe"}, "geometry": {"coordinates": [-122.3, 47.6]}}]})
        return httpx.Response(504)
    places = search(service(handler))
    assert [(p.name, p.address) for p in places] == [("Photon Cafe", "5 Pine St")]


def test_a_filter_photon_does_not_know_is_never_ignored():
    from services.categories import parse_filters
    s = service(lambda r: httpx.Response(200, json={"features": []}) if "photon" in r.url.host else httpx.Response(504))
    with pytest.raises(RuntimeError):
        search(s, filters=parse_filters("wheelchair accessible cafe"))
