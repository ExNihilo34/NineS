from __future__ import annotations

import logging
from urllib.parse import quote_plus
import httpx

logger = logging.getLogger("nines.tts")

COUNTRY_TO_LANG: dict[str, str] = {
    "JP": "ja",
    "FR": "fr",
    "IT": "it",
    "ES": "es",
    "MX": "es",
    "AR": "es",
    "CO": "es",
    "CL": "es",
    "PE": "es",
    "CR": "es",
    "DE": "de",
    "AT": "de",
    "CH": "de",
    "KR": "ko",
    "TH": "th",
    "CN": "zh-CN",
    "TW": "zh-TW",
    "HK": "zh-TW",
    "PT": "pt",
    "BR": "pt",
    "NL": "nl",
    "BE": "fr",
    "GR": "el",
    "TR": "tr",
    "VN": "vi",
    "ID": "id",
    "PL": "pl",
    "CZ": "cs",
    "HU": "hu",
    "SE": "sv",
    "NO": "no",
    "DK": "da",
    "FI": "fi",
    "IL": "iw",
    "AE": "ar",
    "EG": "ar",
    "MA": "ar",
    "IN": "hi",
}


def resolve_tts_lang(country_code: str, destination_hint: str = "") -> str:
    cc = (country_code or "").upper().strip()
    if cc in COUNTRY_TO_LANG:
        return COUNTRY_TO_LANG[cc]
    hint = destination_hint.lower()
    for name, lang in (
        ("japan", "ja"),
        ("tokyo", "ja"),
        ("kyoto", "ja"),
        ("osaka", "ja"),
        ("france", "fr"),
        ("paris", "fr"),
        ("italy", "it"),
        ("rome", "it"),
        ("spain", "es"),
        ("madrid", "es"),
        ("mexico", "es"),
        ("germany", "de"),
        ("berlin", "de"),
        ("korea", "ko"),
        ("seoul", "ko"),
        ("thailand", "th"),
        ("bangkok", "th"),
        ("china", "zh-CN"),
        ("taiwan", "zh-TW"),
        ("portugal", "pt"),
        ("brazil", "pt"),
        ("greece", "el"),
        ("turkey", "tr"),
        ("vietnam", "vi"),
    ):
        if name in hint:
            return lang
    return "en"


async def synthesize_pronunciation_mp3(text: str, lang: str = "ja") -> bytes | None:
    """Fetch a compact MP3 pronunciation audio clip from the public TTS endpoint (free, no key)."""
    cleaned = text.strip()[:180]
    if not cleaned:
        return None
    url = (
        f"https://translate.google.com/translate_tts?ie=UTF-8"
        f"&client=tw-ob&tl={quote_plus(lang)}&q={quote_plus(cleaned)}"
    )
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    try:
        async with httpx.AsyncClient(timeout=8.0, headers=headers) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            if resp.content and len(resp.content) > 256:
                return resp.content
    except Exception as exc:
        logger.warning("TTS audio fetch failed for '%s' (%s): %s", cleaned, lang, exc)
    return None
