"""
Location utilities: Haversine proximity calculation, coordinate validation,
and conservative text-based landmark extraction (never fabricates exact GPS).
"""
import math
import re


def is_valid_coordinates(lat, lng) -> bool:
    """Return True if latitude and longitude are valid finite numbers in range."""
    try:
        if lat is None or lng is None:
            return False
        lat_f = float(lat)
        lng_f = float(lng)
        return -90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0
    except (TypeError, ValueError):
        return False


def haversine_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in meters between two WGS84 coordinates."""
    radius_m = 6_371_000.0
    phi1 = math.radians(float(lat1))
    phi2 = math.radians(float(lat2))
    delta_phi = math.radians(float(lat2) - float(lat1))
    delta_lambda = math.radians(float(lon2) - float(lon1))

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(radius_m * c, 1)


# Common relative location phrases citizens write in plain descriptions
_LOCATION_PATTERNS = [
    r"\b(?:near|opposite|beside|behind|outside|at|in front of|next to|around|along)\s+(?:the\s+|our\s+|my\s+)?([A-Za-z0-9][A-Za-z0-9\s,'\-]{2,48}?)(?=[.,;!?\n]|$|\s+(?:and|but|where|which|since|because|is|are|has|have|was|were|people|rainwater|water|for))",
    r"\b([A-Za-z0-9][A-Za-z0-9\s\-]{2,35}\s+(?:road|street|avenue|lane|marg|nagar|colony|sector|market|bazaar|chowk|junction|circle|bridge|park|school|hospital|station|bus\s+stop|metro|flyover|gate|square|block))\b",
]


def extract_location(description: str) -> dict:
    """
    Extract approximate location mentions from free-text citizen descriptions.
    Never invents exact street numbers or GPS coordinates.
    """
    text = (description or "").strip()
    if not text:
        return {
            "extracted_location": None,
            "mentions": [],
            "is_approximate": True,
            "missing_exact_location": True,
            "note": "No location details were provided in the description.",
        }

    mentions = []
    seen = set()
    for pattern in _LOCATION_PATTERNS:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            phrase = re.sub(r"\s+", " ", match.group(1)).strip(" ,.-")
            key = phrase.lower()
            if len(phrase) >= 3 and key not in seen:
                seen.add(key)
                mentions.append(phrase)

    if not mentions:
        return {
            "extracted_location": None,
            "mentions": [],
            "is_approximate": True,
            "missing_exact_location": True,
            "note": "No specific landmark or road name was detected in the description.",
        }

    primary = mentions[0]
    # Check whether the mention seems vague (e.g. "market", "our street", "road")
    vague_terms = {"market", "road", "street", "area", "corner", "school", "park", "gate", "colony", "lane"}
    is_vague = len(primary.split()) <= 2 and primary.lower() in vague_terms

    return {
        "extracted_location": primary,
        "mentions": mentions[:3],
        "is_approximate": True,
        "missing_exact_location": is_vague or not any(ch.isdigit() for ch in primary),
        "note": (
            "Extracted approximate location hint from citizen text. "
            "Exact address or map pin is still recommended."
        ),
    }
