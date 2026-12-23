"""The card to show a taxi driver. The address on it comes from the map as it is, never from a language model: a wrong
house number on this card strands someone at night."""
from __future__ import annotations

from typing import Any, Optional

from services.tts import COUNTRY_TO_LANG

PLEASE = {
    "ja": "この住所までお願いします。", "fr": "Conduisez-moi à cette adresse, s'il vous plaît.",
    "it": "Mi porti a questo indirizzo, per favore.", "es": "Lléveme a esta dirección, por favor.",
    "de": "Bitte bringen Sie mich zu dieser Adresse.", "ko": "이 주소로 가 주세요.",
    "th": "กรุณาพาไปที่อยู่นี้", "zh-CN": "请送我到这个地址。", "zh-TW": "請送我到這個地址。",
    "pt": "Leve-me a este endereço, por favor.", "nl": "Breng me alstublieft naar dit adres.",
    "el": "Παρακαλώ πηγαίνετέ με σε αυτή τη διεύθυνση.", "tr": "Lütfen beni bu adrese götürün.",
    "vi": "Vui lòng đưa tôi đến địa chỉ này.", "id": "Tolong antar saya ke alamat ini.",
    "pl": "Proszę mnie zawieźć pod ten adres.", "cs": "Prosím, odvezte mě na tuto adresu.",
    "hu": "Kérem, vigyen erre a címre.", "sv": "Kör mig till den här adressen, tack.",
    "no": "Kjør meg til denne adressen, takk.", "da": "Kør mig til denne adresse, tak.",
    "fi": "Viekää minut tähän osoitteeseen, kiitos.", "iw": "בבקשה קח אותי לכתובת הזאת.",
    "ar": "من فضلك خذني إلى هذا العنوان.", "hi": "कृपया मुझे इस पते पर ले चलिए।",
}
ENGLISH = "Please take me to this address."


def make_card(name: str, address: str, country_code: str, local: Optional[dict[str, Any]] = None) -> dict[str, str]:
    """{"please", "name", "address", "english"}: what the driver reads, and the same in English for the traveler.
    `local` is the map's own entry in the language of the place ({"name", "address"}), when it has one."""
    please = PLEASE.get(COUNTRY_TO_LANG.get((country_code or "").upper(), ""), ENGLISH)
    local = local or {}
    shown = local.get("address") or address
    return {"please": please, "name": local.get("name") or name, "address": shown,
            "english": "" if please == ENGLISH and shown == address else f"{ENGLISH} {name}, {address}"}


def card_text(card: dict[str, str]) -> str:
    lines = [f"## {card['please']}", f"# {card['name']}", f"**{card['address']}**"]
    if card["english"]:
        lines.append(f"-# {card['english']}")
    return "\n".join(lines)


def without_name(address: str, name: str) -> str:
    """The map's long address starts with the name of the place: once on the card is enough."""
    parts = [p.strip() for p in (address or "").split(",") if p.strip()]
    if len(parts) > 1 and parts[0].casefold() == (name or "").casefold():
        parts = parts[1:]
    return ", ".join(parts)
