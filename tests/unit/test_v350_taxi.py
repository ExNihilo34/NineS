"""NineS 3.5.0: the taxi card shows the map's address, word for word."""
import asyncio
from types import SimpleNamespace

from services import agent as agent_module
from services.location import GeoDetail, GeoPlace, LocationService
from services.taxi import ENGLISH, PLEASE, card_text, make_card, without_name
from services.tts import COUNTRY_TO_LANG

PLACE = GeoPlace(38.7079, -9.1366, "Baixa", "Lisbon", "", "Portugal", "PT", "Pousada, 31, Praça X, 1100-148, Lisbon, Portugal")


def test_every_language_nines_speaks_has_the_sentence():
    assert set(COUNTRY_TO_LANG.values()) <= set(PLEASE)


def test_the_address_is_the_maps_own():
    card = make_card("Park Hotel", "3-7 Nishi, Tokyo, Japan", "JP", {"name": "パークホテル", "address": "西3-7, 東京都"})
    text = card_text(card)
    assert "パークホテル" in text and "西3-7, 東京都" in text and "Park Hotel, 3-7 Nishi, Tokyo, Japan" in text
    plain = make_card("Inn", "1 Main St, Boise", "US")
    assert plain["please"] == ENGLISH and plain["english"] == "" and card_text(plain).count("\n") == 2
    assert without_name("Inn, 1 Main St, Boise", "inn") == "1 Main St, Boise" and without_name("Inn", "Inn") == "Inn"


def _agent(detail, local=None, saved=None):
    async def geocode_detail(q, near=None):
        return detail

    async def local_entry(q, lat, lon):
        return local

    async def set_hotel_base(**kw):
        saved.update(kw)

    async def get_user_state(uid):
        return None
    a = agent_module.TravelCompanionAgent.__new__(agent_module.TravelCompanionAgent)
    a.location_service = SimpleNamespace(geocode_detail=geocode_detail, local_entry=local_entry)
    a.storage = SimpleNamespace(set_hotel_base=set_hotel_base, get_user_state=get_user_state)
    return a


def test_the_hotel_is_saved_and_a_whole_city_is_refused():
    saved = {}
    card = asyncio.run(_agent(GeoDetail(PLACE, "Pousada", "spot"), saved=saved).make_hotel_card(1, "Pousada, Lisbon"))
    assert card["address"] == saved["hotel_address"] == "31, Praça X, 1100-148, Lisbon, Portugal"
    assert saved["hotel_name"] == "Pousada" and "miles" not in card
    assert asyncio.run(_agent(GeoDetail(PLACE, "Lisbon", "city"), saved={}).make_hotel_card(1, "Lisbon")) is None


def test_a_place_keeps_its_own_address_and_far_entries_are_ignored():
    hit = {"lat": "38.7079", "lon": "-9.1366", "display_name": "Pousada, 31, Praça X, Lisboa", "name": "Pousada"}

    async def go():
        s = LocationService.__new__(LocationService)

        async def get(url, params):
            return [hit]

        async def reverse(lat, lon):
            return GeoPlace(lat, lon, "Baixa", "Lisbon", "", "Portugal", "PT", "131, Rua Y, Lisbon")
        s._nominatim_get, s._nominatim_reverse_geocode = get, reverse
        return (await s._nominatim_geocode("x"), await s.local_entry("x", 38.7079, -9.1366),
                await s.local_entry("x", 38.75, -9.1366))
    place, near, far = asyncio.run(go())
    assert place.formatted_address.startswith("Pousada, 31") and place.neighborhood == "Baixa"
    assert near == {"name": "Pousada", "address": "31, Praça X, Lisboa"} and far is None
