"""Every kind of place NineS can look up, in one table.

Each category lists:
  - words / phrases that mean the user wants it (matched as whole words)
  - the Google Places text query to run
  - the OpenStreetMap tags to search (free fallback when there's no Google key)
  - whether OSM places of this kind usually have no name (restrooms, parking...)

Order matters: more specific categories come first ("sports bar" before "bar",
"urgent care" before "hospital", "ice cream" before "cafe").
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from services.live_config import load_keywords


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    words: tuple[str, ...]
    google: str
    osm: dict[str, tuple[str, ...]]
    unnamed_ok: bool = False


@dataclass
class SearchFilters:
    open_now: bool = False
    late_night: bool = False
    price: str | None = None          # "cheap" | "splurge"
    wheelchair: bool = False
    dog_friendly: bool = False
    diets: list[str] = field(default_factory=list)  # vegan, vegetarian, halal, kosher, gluten-free
    cuisine: str | None = None        # "ramen", "sushi", "tacos"...

    def any(self) -> bool:
        return bool(self.open_now or self.late_night or self.price or self.wheelchair
                    or self.dog_friendly or self.diets or self.cuisine)

    def key(self) -> tuple:
        return (self.open_now, self.late_night, self.price, self.wheelchair,
                self.dog_friendly, tuple(sorted(self.diets)), self.cuisine)

    def describe(self) -> str:
        bits = ([self.cuisine] if self.cuisine else []) + list(self.diets)
        if self.price:
            bits.append("budget" if self.price == "cheap" else "upscale")
        if self.late_night:
            bits.append("open late")
        elif self.open_now:
            bits.append("open now")
        if self.wheelchair:
            bits.append("wheelchair accessible")
        if self.dog_friendly:
            bits.append("dog-friendly")
        return ", ".join(bits)


C = Category
CATEGORIES: tuple[Category, ...] = (
    # --- urgent / practical -------------------------------------------------
    C("restroom", "Public restroom", ("restroom", "restrooms", "bathroom", "bathrooms", "toilet",
      "toilets", "wc", "loo", "washroom", "pee"), "public restroom",
      {"amenity": ("toilets",)}, unnamed_ok=True),
    C("urgent_care", "Urgent care", ("urgent care", "walk-in clinic", "walk in clinic", "clinic",
      "doctor", "doctors", "gp"), "urgent care clinic", {"amenity": ("clinic", "doctors")}),
    C("hospital", "Hospital", ("hospital", "hospitals", "er", "emergency room", "emergency",
      "ambulance"), "hospital emergency room", {"amenity": ("hospital",)}),
    C("dentist", "Dentist", ("dentist", "dentists", "dental", "toothache", "tooth"), "dentist",
      {"amenity": ("dentist",)}),
    C("pharmacy", "Pharmacy", ("pharmacy", "pharmacies", "drugstore", "chemist", "medicine",
      "ibuprofen", "tylenol", "advil", "bandaid", "band-aid", "prescription"), "pharmacy",
      {"amenity": ("pharmacy",)}),
    C("police", "Police", ("police", "cop", "cops", "stolen", "theft", "robbed", "police report"),
      "police station", {"amenity": ("police",)}),
    C("embassy", "Embassy / consulate", ("embassy", "consulate", "passport", "lost passport",
      "passport stolen", "stolen passport", "new passport"), "US embassy consulate",
      {"office": ("diplomatic",), "amenity": ("embassy",)}),
    C("currency_exchange", "Currency exchange", ("currency exchange", "exchange money",
      "change money", "money exchange", "bureau de change", "forex", "exchange currency"),
      "currency exchange", {"amenity": ("bureau_de_change",)}),
    C("atm", "ATM / bank", ("atm", "atms", "cash", "bank", "withdraw", "cash machine"),
      "ATM", {"amenity": ("atm", "bank")}, unnamed_ok=True),
    C("sim", "SIM card / phone shop", ("sim", "sim card", "esim", "e-sim", "prepaid sim",
      "phone store", "phone shop", "data plan", "phone repair", "cracked screen", "charger",
      "adapter", "plug adapter"), "SIM card mobile phone store",
      {"shop": ("mobile_phone", "telecommunication", "electronics")}),
    C("laundry", "Laundry", ("laundry", "laundromat", "laundrette", "wash clothes",
      "dry cleaning", "dry cleaner"), "laundromat", {"shop": ("laundry", "dry_cleaning")}),
    C("luggage", "Luggage storage", ("luggage storage", "store luggage", "store my luggage",
      "store bags", "store my bags", "bag storage", "left luggage", "luggage locker", "lockers"),
      "luggage storage", {"amenity": ("luggage_locker",), "shop": ("luggage_storage",)},
      unnamed_ok=True),
    C("post", "Post office", ("post office", "mail", "postcard", "postcards", "stamps", "ship"),
      "post office", {"amenity": ("post_office",)}),
    C("tourist_info", "Tourist information", ("tourist info", "tourist information",
      "visitor center", "visitor centre", "information center"), "tourist information center",
      {"tourism": ("information",)}),
    # --- getting around -----------------------------------------------------
    C("ferry", "Ferry", ("ferry", "ferries", "ferry terminal", "boat"), "ferry terminal",
      {"amenity": ("ferry_terminal",)}),
    C("airport", "Airport services", ("airport", "lounge", "airport lounge", "terminal"),
      "airport", {"aeroway": ("terminal", "aerodrome")}),
    C("bike_share", "Bike / scooter share", ("bike share", "bike rental", "rent a bike",
      "bikes", "bike", "scooter", "scooters", "e-scooter", "lime", "citi bike"),
      "bike share scooter rental", {"amenity": ("bicycle_rental", "kick-scooter_rental")},
      unnamed_ok=True),
    C("taxi", "Taxi stand", ("taxi", "taxis", "cab", "cabs", "taxi stand", "taxi rank"),
      "taxi stand", {"amenity": ("taxi",)}, unnamed_ok=True),
    C("car_rental", "Car rental", ("car rental", "rent a car", "rental car", "hire a car",
      "car hire"), "car rental", {"amenity": ("car_rental",)}),
    C("ev_charging", "EV charging", ("ev charging", "charging station", "charge my car",
      "supercharger", "ev charger", "electric car"), "EV charging station",
      {"amenity": ("charging_station",)}, unnamed_ok=True),
    C("gas", "Gas station", ("gas station", "gas", "petrol", "fuel", "fill up"), "gas station",
      {"amenity": ("fuel",)}),
    C("parking", "Parking", ("parking", "park my car", "car park", "garage"), "parking",
      {"amenity": ("parking",)}, unnamed_ok=True),
    C("transit", "Transit", ("train", "trains", "metro", "subway", "station", "bus", "buses",
      "transit", "tram", "light rail", "rail ticket", "train tickets"), "transit station",
      {"railway": ("station", "subway_entrance", "tram_stop"), "highway": ("bus_stop",)}),
    # --- food & drink (specific first) ----------------------------------------
    C("dessert", "Dessert", ("dessert", "desserts", "ice cream", "gelato", "sweets",
      "chocolate", "donut", "donuts", "doughnut"), "dessert ice cream",
      {"amenity": ("ice_cream",), "shop": ("confectionery", "pastry", "chocolate")}),
    C("bakery", "Bakery", ("bakery", "bakeries", "bread", "croissant", "pastry", "pastries"),
      "bakery", {"shop": ("bakery", "pastry")}),
    C("breakfast", "Breakfast / brunch", ("breakfast", "brunch", "pancakes", "eggs benedict"),
      "breakfast brunch", {"amenity": ("cafe", "restaurant")}),
    C("cafe", "Cafe", ("coffee", "cafe", "cafes", "espresso", "latte", "matcha", "tea"),
      "coffee shop", {"amenity": ("cafe",), "shop": ("coffee",)}),
    C("coworking", "Coworking / Wi-Fi", ("coworking", "co-working", "work remotely",
      "laptop", "wifi", "wi-fi", "place to work", "work from"), "coworking space cafe with wifi",
      {"amenity": ("coworking_space",), "office": ("coworking",)}),
    C("food_market", "Food market / food hall", ("food market", "food hall", "market",
      "markets", "food court", "street food", "night market"), "food market food hall",
      {"amenity": ("marketplace", "food_court")}),
    C("late_food", "Late-night food", ("late night food", "late-night food", "late night eats",
      "midnight snack", "drunk food", "food open late", "eat late"), "late night food",
      {"amenity": ("fast_food", "restaurant")}),
    C("supermarket", "Grocery / convenience", ("grocery", "groceries", "supermarket",
      "7-eleven", "convenience store", "convenience", "snack", "snacks", "water bottle"),
      "grocery store", {"shop": ("supermarket", "convenience", "grocery")}),
    C("sports_bar", "Sports bar", ("sports bar", "watch the game", "watch the match",
      "watch football", "watch soccer", "watch the fight"), "sports bar",
      {"amenity": ("bar", "pub")}),
    C("nightclub", "Club / music venue", ("club", "clubs", "nightclub", "nightclubs", "edm",
      "dj", "djs", "techno", "house music", "house", "bass", "dnb", "drum and bass", "dubstep",
      "rave", "raves", "dancing", "live music", "concert", "concerts", "gig", "gigs",
      "music venue", "venues"), "nightclub music venue",
      {"amenity": ("nightclub", "music_venue")}),
    C("comedy_theater", "Theater / cinema / comedy", ("theater", "theatre", "musical",
      "broadway", "cinema", "movie", "movies", "comedy", "stand-up", "standup", "comedy club",
      "play", "opera", "ballet"), "theater comedy club cinema",
      {"amenity": ("theatre", "cinema", "arts_centre")}),
    C("bar", "Bar", ("bar", "bars", "pub", "pubs", "drink", "drinks", "cocktail", "cocktails",
      "beer", "wine bar", "brewery", "nightlife", "happy hour"), "bar",
      {"amenity": ("bar", "pub", "biergarten")}),
    C("restaurant", "Restaurant", ("eat", "food", "restaurant", "restaurants", "dinner",
      "lunch", "hungry", "meal", "nearby", "around me"), "restaurant",
      {"amenity": ("restaurant", "fast_food", "cafe", "food_court")}),
    # --- things to do -------------------------------------------------------
    C("viewpoint", "Viewpoint", ("viewpoint", "view", "views", "lookout", "sunset", "sunrise",
      "skyline", "photo spot", "photo spots", "scenic"), "scenic viewpoint",
      {"tourism": ("viewpoint",)}),
    C("beach", "Beach", ("beach", "beaches", "swim", "swimming"), "beach",
      {"natural": ("beach",)}),
    C("hiking", "Hiking", ("hike", "hikes", "hiking", "trail", "trails", "trek", "nature walk"),
      "hiking trail", {"leisure": ("nature_reserve",), "highway": ("trailhead",)}),
    C("park", "Park", ("park", "parks", "garden", "gardens", "picnic", "green space"), "park",
      {"leisure": ("park", "garden")}),
    C("kids", "Kid-friendly", ("kids", "kid", "children", "child", "family", "playground",
      "zoo", "aquarium", "toddler"), "kid friendly family attraction",
      {"leisure": ("playground",), "tourism": ("zoo", "aquarium", "theme_park")}),
    C("stadium", "Stadium / arena", ("stadium", "arena", "ballpark", "sports game", "game tonight"),
      "stadium arena", {"leisure": ("stadium",)}),
    C("spa", "Spa / massage", ("spa", "massage", "sauna", "onsen", "hammam", "bathhouse"),
      "spa massage", {"shop": ("massage",), "leisure": ("spa", "sauna")}),
    C("gym", "Gym", ("gym", "gyms", "workout", "work out", "fitness", "yoga", "lift"),
      "gym", {"leisure": ("fitness_centre",)}),
    C("souvenir", "Souvenirs", ("souvenir", "souvenirs", "gift", "gifts", "gift shop"),
      "souvenir gift shop", {"shop": ("gift", "souvenir")}),
    C("bookstore", "Bookstore", ("bookstore", "bookstores", "bookshop", "books", "book"),
      "bookstore", {"shop": ("books",)}),
    C("shopping", "Shopping", ("shopping", "shop", "shops", "mall", "malls", "clothes",
      "clothing", "boutique", "department store", "outlet"), "shopping mall boutiques",
      {"shop": ("mall", "department_store", "clothes", "boutique")}),
    # 4.2.0: museums on their own. On the free map "artwork" is every tiled wall and plaque, which buried them.
    C("museum", "Museums", ("museum", "museums", "gallery", "galleries", "art gallery", "art",
      "exhibition", "exhibitions"), "museums art galleries", {"tourism": ("museum", "gallery")}),
    C("attraction", "Sights", ("sights", "sightseeing", "attraction",
      "attractions", "landmark", "landmarks", "tour", "tours", "things to do"), "tourist attractions museums",
      {"tourism": ("attraction", "museum", "gallery")}),
    C("hotel", "Hotel", ("hotel", "hotels", "hostel", "hostels", "place to stay",
      "accommodation"), "hotel", {"tourism": ("hotel", "hostel", "guest_house")}),
)
BY_KEY = {c.key: c for c in CATEGORIES}

# Dishes / cuisines: a restaurant search narrowed to that food.
# word in the question -> OpenStreetMap cuisine tag
CUISINES: dict[str, str] = {
    "ramen": "ramen", "sushi": "sushi", "pizza": "pizza", "burger": "burger", "burgers": "burger",
    "taco": "mexican", "tacos": "mexican", "mexican": "mexican", "thai": "thai", "pho": "vietnamese",
    "vietnamese": "vietnamese", "indian": "indian", "curry": "indian", "chinese": "chinese",
    "dim sum": "chinese", "dumplings": "chinese", "japanese": "japanese", "korean": "korean",
    "bbq": "barbecue", "barbecue": "barbecue", "korean bbq": "korean", "steak": "steak_house",
    "steakhouse": "steak_house", "seafood": "seafood", "oysters": "seafood", "fish": "seafood",
    "italian": "italian", "pasta": "italian", "french": "french", "greek": "greek",
    "mediterranean": "mediterranean", "middle eastern": "lebanese", "falafel": "falafel",
    "kebab": "kebab", "shawarma": "kebab", "noodles": "noodle", "sandwich": "sandwich",
    "sandwiches": "sandwich", "bagel": "bagel", "chicken": "chicken", "fried chicken": "chicken",
    "tapas": "spanish", "spanish": "spanish", "ethiopian": "ethiopian", "local food": "regional",
    "local cuisine": "regional",
}
# These double as languages/nationalities ("say thank you in Japanese"), so they only mean
# food when the question is clearly about eating.
NATIONALITY_CUISINES = {
    "mexican", "thai", "vietnamese", "indian", "chinese", "japanese", "korean", "italian",
    "french", "greek", "mediterranean", "middle eastern", "spanish", "ethiopian",
}
FOOD_CONTEXT = (
    "food", "eat", "eats", "eating", "restaurant", "restaurants", "dinner", "lunch", "breakfast",
    "brunch", "cuisine", "hungry", "meal", "place", "places", "spot", "spots", "takeout",
    "take-out", "delivery",
)

_WORD_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")


def _matches(text: str, words: set[str], phrase: str) -> bool:
    if " " in phrase:
        return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None
    return phrase in words


def custom_category(name: str) -> Category:
    """A category you created from Discord (/keyword add karaoke): Google searches the
    word itself; OpenStreetMap looks for places with that word in their name."""
    name = name.strip().lower()
    return Category(f"custom:{name}", name.title(), (name,), name, {})


def resolve_key(key: str) -> Category | None:
    if key in BY_KEY:
        return BY_KEY[key]
    if key.startswith("custom:"):
        return custom_category(key.split(":", 1)[1])
    return None


def match_category(text: str) -> Category | None:
    """The first category whose words appear in `text` (a key like "cafe" also works).
    Your custom keywords (/keyword) are checked first; removed words are ignored."""
    if not text:
        return None
    t = text.lower().strip()
    direct = resolve_key(t)
    if direct:
        return direct
    words = set(_WORD_RE.findall(t))
    kw = load_keywords()
    for phrase in sorted(kw["added"], key=len, reverse=True):
        if _matches(t, words, phrase):
            cat = resolve_key(kw["added"][phrase])
            if cat:
                return cat
    removed = set(kw["removed"])
    for cat in CATEGORIES:
        if any(_matches(t, words, w) for w in cat.words if w not in removed):
            return cat
    # "I want a steak" / "ramen?": a dish means a restaurant.
    if _find_cuisine(t, words):
        return BY_KEY["restaurant"]
    return None


def _find_cuisine(t: str, words: set[str]) -> str | None:
    food_context = any(_matches(t, words, w) for w in FOOD_CONTEXT)
    for phrase in sorted(CUISINES, key=len, reverse=True):
        if _matches(t, words, phrase) and (phrase not in NATIONALITY_CUISINES or food_context):
            return phrase
    return None


def parse_filters(text: str) -> SearchFilters:
    t = (text or "").lower()
    words = set(_WORD_RE.findall(t))
    f = SearchFilters()

    def has(*phrases: str) -> bool:
        return any(_matches(t, words, p) for p in phrases)

    f.late_night = has("open late", "late night", "late-night", "after midnight", "24 hours",
                       "24/7", "24 hour", "all night", "still open at")
    f.open_now = f.late_night or has("open now", "still open", "right now", "currently open",
                                     "open today")
    if has("cheap", "budget", "affordable", "inexpensive", "cheapest", "low cost", "not expensive"):
        f.price = "cheap"
    elif has("fancy", "upscale", "fine dining", "splurge", "high end", "high-end", "luxury",
             "michelin", "special occasion"):
        f.price = "splurge"
    f.wheelchair = has("wheelchair", "accessible", "accessibility", "step-free", "step free")
    f.dog_friendly = has("dog", "dogs", "dog-friendly", "dog friendly", "pet friendly",
                         "pet-friendly", "with my dog", "puppy")
    f.cuisine = _find_cuisine(t, words)
    for diet, phrases in (
        ("vegan", ("vegan", "plant-based", "plant based")),
        ("vegetarian", ("vegetarian", "veggie", "no meat")),
        ("halal", ("halal",)),
        ("kosher", ("kosher",)),
        ("gluten-free", ("gluten-free", "gluten free", "celiac", "coeliac")),
    ):
        if has(*phrases):
            f.diets.append(diet)
    return f
