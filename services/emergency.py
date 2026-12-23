"""Emergency numbers by country (3.6.0): police, ambulance, fire.

Built on 2026-12-23 from two public lists, and only where both name the same number for all three services:
Wikipedia, "List of emergency telephone numbers" (which number is for what), and Microsoft Learn, "Emergency numbers
for countries" (which numbers a phone network treats as emergency calls). Numbers do change: the screens say where
these come from. A country that is missing here is missing on purpose, because the lists disagree, are incomplete, or (Colombia)
do not settle on one main number."""

ONE_NUMBER = {
    "000": ("AU CX "),
    "111": ("NZ "),
    "112": ("AZ BG CY CZ DK EE ES FI FO GE GF GH GL GP HR HU ID IE IN IS IT KE KG KW KZ LT LU LV MD MQ MT NG NL "
            "PT RE RO SC SE SK TJ TL TR YT "),
    "1515": ("LY "),
    "911": ("AG AI AM AR AS BM BS BZ CA CR DO EC ET FJ GD GU JO KY LC LR MP MX PA PH PR PY SA TC US UY VE VI "),
    "999": ("BD BH CK GB GG GI HK IM JE MY QA SD ZM "),
    "9999": ("OM "),
}
THREE_NUMBERS = {
    "AD": "110 116 118", "AE": "999 998 997", "AL": "129 127 128", "AT": "112 144 122", "BA": "122 124 123",
    "BB": "211 511 311", "BE": "101 112 112", "BF": "17 112 18", "BJ": "117 112 118", "BL": "17 17 18",
    "BR": "190 192 193", "BT": "113 112 110", "BW": "999 997 998", "BY": "102 103 101", "CH": "117 144 118",
    "CI": "110 185 180", "CL": "133 131 132", "CN": "110 120 119", "DE": "110 112 112",
    "DJ": "17 19 18", "EG": "122 123 180", "FR": "17 112 112", "GM": "117 116 118", "GQ": "114 112 115",
    "GR": "100 166 199", "IL": "100 101 102", "JM": "119 110 110", "JP": "110 119 119", "KH": "117 119 118",
    "KR": "112 119 119", "LB": "112 140 175", "LI": "117 144 118", "LK": "119 110 110", "MA": "19 15 15",
    "MC": "17 112 112", "ME": "122 124 123", "MF": "17 15 18", "MK": "192 194 193", "MR": "117 101 118",
    "MU": "112 114 115", "MW": "997 998 999", "MZ": "119 117 198", "NE": "17 15 18", "NO": "112 113 110",
    "NP": "100 102 101", "PG": "112 111 110", "PK": "15 115 16", "PL": "997 999 998", "RS": "192 194 193",
    "RU": "102 103 101", "RW": "112 912 112", "SG": "999 995 995", "SI": "113 112 112", "SN": "17 1515 18",
    "SO": "888 999 555", "SV": "911 132 913", "SX": "911 912 919", "SZ": "999 977 933", "TH": "191 1669 199",
    "TN": "197 190 198", "TT": "999 811 990", "TW": "110 119 119", "TZ": "112 115 114", "UZ": "102 103 101",
    "VN": "113 115 114", "ZA": "10111 10177 10177",
}
_BY_COUNTRY = {code: number for number, codes in ONE_NUMBER.items() for code in codes.split()}


def emergency(country_code: str) -> str:
    """"112 (All emergencies)" or "110 (Police) / 120 (Ambulance) / 119 (Fire)"; "" when the lists do not agree."""
    code = (country_code or "").upper()
    if code in _BY_COUNTRY:
        return f"{_BY_COUNTRY[code]} (All emergencies)"
    if code not in THREE_NUMBERS:
        return ""
    police, ambulance, fire = THREE_NUMBERS[code].split()
    if ambulance == fire:
        return f"{police} (Police) / {ambulance} (Ambulance & Fire)"
    return f"{police} (Police) / {ambulance} (Ambulance) / {fire} (Fire)"
