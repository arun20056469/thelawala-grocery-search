from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional, Set

from rapidfuzz import fuzz, process


# Local, deterministic aliases. Add terms only when they are supported by the
# catalog/logs or verified by a domain speaker; this is not general translation.
SYNONYM_MAP = {
    "paalu": "milk", "paal": "milk", "palu": "milk", "doodh": "milk", "दूध": "milk", "పాలు": "milk",
    "gede paalu": "buffalo milk",
    "perugu": "curd", "పెరుగు": "curd", "dahi": "curd", "दही": "curd",
    "majjiga": "buttermilk", "మజ్జిగ": "buttermilk", "chaas": "buttermilk",
    "venna": "butter", "neyyi": "ghee", "నెయ్యి": "ghee",
    "no salt butter": "unsalted butter",
    "panner": "paneer", "paner": "paneer", "panneer": "paneer",
    "biyyam": "rice", "బియ్యం": "rice", "kandi pappu": "toor dal", "కంది పప్పు": "toor dal",
    "kandipappu": "toor dal", "pappu": "dal", "pesara pappu": "moong dal", "pesarapappu": "moong dal",
    "senaga pappu": "chana dal", "biyyam pindi": "rice flour", "aata": "atta", "ata": "atta",
    "ullipaya": "onion", "ఉల్లిపాయ": "onion", "pyaaz": "onion", "pyaz": "onion",
    "tamata": "tomato", "tamatar": "tomato", "టమాట": "tomato",
    "aloo": "potato", "alu": "potato", "vankaya": "brinjal", "baingan": "brinjal", "eggplant": "brinjal",
    "bendakaya": "lady finger", "bhindi": "lady finger", "munagakaya": "drumstick",
    "moringa": "drumstick", "keera": "cucumber", "kheera": "cucumber",
    "allam": "ginger", "adrak": "ginger", "vellulli": "garlic", "lehsun": "garlic",
    "kothimeera": "coriander leaves", "palakura": "spinach", "palak": "spinach",
    "nimmakaya": "lemon", "నిమ్మకాయ": "lemon", "nimbu": "lemon",
    "pasupu": "turmeric powder", "పసుపు": "turmeric powder", "haldi": "turmeric powder",
    "jeera": "cumin seeds", "avalu": "mustard seeds", "miriyalu": "black pepper",
    "chintapandu": "tamarind", "చింతపండు": "tamarind", "imli": "tamarind",
    "chai": "tea", "maggi": "instant noodles", "maggie": "instant noodles",
    "dish wash": "dishwash", "phenyl": "floor cleaner", "harpic": "toilet cleaner",
    "sabbu": "bath soap", "pampers": "baby diapers",
    "choclate": "chocolate", "chocolaate": "chocolate", "turmaric": "turmeric",
    "bscuits": "biscuits", "drumsticck": "drumstick",
    "red lentils": "masoor dal", "lentils": "dal",
    "sooji": "rava", "semolina": "rava", "idly rava": "rava", "rava idli": "rava",
    "all purpose flour": "maida", "atukulu": "poha",
    "bellam": "jaggery", "jaggery": "jaggery",
    "kobbari kaya": "coconut", "kobbari": "coconut", "coconut": "coconut",
    "kobbari nune": "coconut oil", "kobbari noone": "coconut oil",
    "kobbari neellu": "coconut water", "kobbari neelu": "coconut water",
    "lauki": "bottle gourd", "bottle gourd": "bottle gourd",
    "sarson": "mustard", "sarson oil": "mustard oil", "mustard oil": "mustard oil",
    "nuvvula nune": "gingelly oil", "nuvvula nuune": "gingelly oil",
    "nuvvula noone": "gingelly oil", "nuvvvula noone": "gingelly oil",
    "verusenaga nune": "groundnut oil", "peanut oil": "groundnut oil",
    "refined oil": "oil", "low fat milk": "toned milk",
    "seb": "apple", "apple": "apple",
    "benda kaya": "lady finger", "kotimira": "coriander leaves",
    "facewash": "face wash", "surf": "detergent powder",
    "chai patti": "tea powder", "thenne": "honey", "tene": "honey",
    "toor daal": "toor dal", "turmeeric": "turmeric", "tumeric": "turmeric",
    "toomoto": "tomato", "tommatoes": "tomato", "toatos": "tomato",
    "sona masoori riice": "sona masoori rice", "soapp": "soap",
    "shving foam": "shaving foam", "mik": "milk", "paci mirchi": "green chilli",
    "mirchhi": "chilli", "manges": "mango", "kodi gudu": "eggs", "koddi guddu": "eggs",
    "egg": "eggs",
    # Dals / pulses: English and regional names for the same product.
    "green gram": "moong dal", "green grams": "moong dal", "green gram dal": "moong dal",
    "black gram": "urad dal", "black grams": "urad dal", "black gram dal": "urad dal",
    "pigeon pea": "toor dal", "pigeon peas": "toor dal", "pigeon pea dal": "toor dal",
    "bengal gram": "chana dal", "bengal grams": "chana dal",
    "split chickpea": "chana dal", "split chickpeas": "chana dal",
    # Water / soft drinks: catalogue sells these under different words.
    "water bottle": "drinking water", "mineral water": "drinking water",
    "packaged water": "drinking water", "bottled water": "drinking water",
    "soft drink": "cola", "soft drinks": "cola", "cold drink": "cola", "cold drinks": "cola",
    # Generic fresh dairy phrases: the adjective is redundant for search.
    "fresh milk": "milk", "fresh curd": "curd", "fresh paneer": "paneer",
    "fresh butter": "butter", "fresh ghee": "ghee",
    # Common colour-qualified names for products the catalogue sells generically.
    "white rice": "rice", "white sugar": "sugar", "white flour": "maida",
    "black tea": "tea", "yellow dal": "moong dal", "red dal": "masoor dal",
}

BRAND_ALIASES = {
    "godavari": "godavari dairy",
    "amma kitchen": "ammas kitchen",
    "deccan gold": "deccan gold",
    "thela select": "thela select",
    "thela fresh": "thela fresh",
    "krishna valley": "krishna valley",
    "golconda": "golconda grains",
    "annapurna": "annapurna mills",
    "banjara": "banjara spice",
    "malabar": "malabar leaf",
}

# Price-related terms act as sorting intent. Keeping "price" here also avoids
# fuzzy-correcting it to unrelated catalogue words such as "ice".
CHEAP_TOKENS = {"cheap", "cheapest", "lowest", "budget", "affordable", "price"}


@dataclass
class ParsedQuery:
    raw_query: str
    normalized_query: str
    expanded_query: str
    tokens: list[str] = field(default_factory=list)
    max_price: Optional[float] = None
    min_price: Optional[float] = None
    sort_by_price_asc: bool = False
    target_size_val: Optional[float] = None
    target_size_unit: Optional[str] = None
    explicit_brand: Optional[str] = None
    is_flavor_or_sweet_milk: bool = False


class QueryParser:
    def __init__(self, known_brands: Set[str], vocabulary: Set[str]) -> None:
        self.known_brands = {brand.lower().strip() for brand in known_brands if brand}
        self.vocab = sorted(
            {word for word in vocabulary if len(word) >= 3}
            | {word for phrase in SYNONYM_MAP.values() for word in phrase.split() if len(word) >= 3}
            | {word for phrase in SYNONYM_MAP for word in phrase.split() if len(word) >= 3 and word.isascii()}
        )
        self.vocab_set = set(self.vocab)

    def _correct_token(self, token: str) -> str:
        # Never fuzzy-correct structural words ("pack" must not become
        # "packaged", which would break the real product word "soap").
        if token in {"and", "the", "for", "with", "new", "pack", "pcs", "of", "packet", "pieces", "nos"}:
            return token
        # Check the curated aliases first, so short words like "egg", "alu"
        # and "ata" are not skipped by the length guard below.
        if token in SYNONYM_MAP:
            return SYNONYM_MAP[token]
        if len(token) <= 3 or not token.isascii() or token.isdigit() or token in self.vocab_set:
            return token

        # Simple English plurals: potatoes -> potato, tomatoes -> tomato.
        if token.endswith("es") and token[:-2] in self.vocab_set:
            return token[:-2]
        if token.endswith("s") and token[:-1] in self.vocab_set:
            return token[:-1]

        collapsed = re.sub(r"(.)\1{2,}", r"\1\1", token)
        if collapsed in SYNONYM_MAP:
            return SYNONYM_MAP[collapsed]
        collapsed = re.sub(r"(.)\1+", r"\1", token)
        if collapsed in SYNONYM_MAP:
            return SYNONYM_MAP[collapsed]

        # Avoid aggressive fuzzy correction for short tokens; use a high threshold.
        # Never correct to generic stop words - that turns gibberish like
        # "xyz123random" into "and" and causes false-positive matches.
        stop = {"and", "the", "for", "with", "new", "pack", "pcs", "of", "packet", "pieces", "nos"}
        match = process.extractOne(token, self.vocab, scorer=fuzz.WRatio, score_cutoff=88)
        if match and match[0] not in stop:
            return match[0]
        return token

    @staticmethod
    def _replace_phrases(query: str) -> str:
        for source, target in sorted(SYNONYM_MAP.items(), key=lambda item: len(item[0]), reverse=True):
            pattern = rf"(?<!\w){re.escape(source)}(?!\w)"
            query = re.sub(pattern, target, query)
        return query

    def parse(self, raw_query: str) -> ParsedQuery:
        q = " ".join(str(raw_query or "").strip().lower().split())
        normalized = q
        max_price = min_price = None
        sort_by_price = False

        # Explicit budget constraints, including ₹, Rs and comparison operators.
        price_patterns = [
            (r"(?:under|below|less\s+than|upto|up\s+to|within|max|<=)\s*(?:₹|rs\.?\s*)?(\d+(?:\.\d+)?)", "max"),
            (r"(?:above|over|more\s+than|>=)\s*(?:₹|rs\.?\s*)?(\d+(?:\.\d+)?)", "min"),
        ]
        for pattern, kind in price_patterns:
            match = re.search(pattern, q)
            if match:
                amount = float(match.group(1))
                if kind == "max":
                    max_price = amount
                else:
                    min_price = amount
                q = (q[:match.start()] + " " + q[match.end():]).strip()

        words = []
        for word in q.split():
            if word in CHEAP_TOKENS:
                sort_by_price = True
            else:
                words.append(word)
        q = " ".join(words)

        size_value = None
        size_unit = None
        pack_match = re.search(r"\bpack\s+of\s+(\d+(?:\.\d+)?)\b", q)
        size_match = re.search(
            r"\b(\d+(?:\.\d+)?)\s*(kg|kgs|g|gm|gms|gram|grams|l|ltr|ltrs|litre|litres|liter|liters|ml|pcs|pieces|nos)\b",
            q,
        )
        if pack_match:
            size_value, size_unit = float(pack_match.group(1)), "pcs"
            q = (q[:pack_match.start()] + " " + q[pack_match.end():]).strip()
        elif size_match:
            amount = float(size_match.group(1))
            unit = size_match.group(2)
            if unit in {"kg", "kgs"}:
                size_value, size_unit = amount * 1000, "g"
            elif unit in {"g", "gm", "gms", "gram", "grams"}:
                size_value, size_unit = amount, "g"
            elif unit in {"l", "ltr", "ltrs", "litre", "litres", "liter", "liters"}:
                size_value, size_unit = amount * 1000, "ml"
            elif unit == "ml":
                size_value, size_unit = amount, "ml"
            else:
                size_value, size_unit = amount, "pcs"
            q = (q[:size_match.start()] + " " + q[size_match.end():]).strip()
        else:
            # Bare numeric pack-size shorthand is ambiguous. Only interpret it for
            # common categories and only when it is the final token.
            bare = re.search(r"\b(\d+(?:\.\d+)?)\s*$", q)
            if bare:
                amount = float(bare.group(1))
                prefix = q[:bare.start()].strip()
                if re.search(r"\b(atta|rice|dal|flour|sugar|poha|rava)\b", prefix):
                    size_value, size_unit = amount * 1000, "g"
                    q = prefix
                elif re.search(r"\b(eggs?)\b", prefix):
                    size_value, size_unit = amount, "pcs"
                    q = prefix

        explicit_brand = None
        for brand in sorted(self.known_brands, key=len, reverse=True):
            if re.search(rf"(?<!\w){re.escape(brand)}(?!\w)", q):
                explicit_brand = brand
                break
        if explicit_brand is None:
            for alias, canonical in sorted(BRAND_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
                if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", q):
                    explicit_brand = canonical
                    break

        expanded = self._replace_phrases(q)
        corrected = [self._correct_token(token) for token in expanded.split()]
        expanded = self._replace_phrases(" ".join(corrected))
        tokens = expanded.split()
        flavor_terms = {"chocolate", "flavoured", "flavored", "badam", "strawberry", "powder"}
        is_flavored = any(token in flavor_terms for token in tokens)

        return ParsedQuery(
            raw_query=raw_query,
            normalized_query=normalized,
            expanded_query=expanded,
            tokens=tokens,
            max_price=max_price,
            min_price=min_price,
            sort_by_price_asc=sort_by_price,
            target_size_val=size_value,
            target_size_unit=size_unit,
            explicit_brand=explicit_brand,
            is_flavor_or_sweet_milk=is_flavored,
        )
