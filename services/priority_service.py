"""
Transparent, explainable priority recommendation service.
AI-generated priority is strictly a recommendation until reviewed by an admin.
"""


# Keyword groups used for transparent rule-based scoring
_CRITICAL_KEYWORDS = [
    "electrocution", "live wire", "exposed wire", "sparking", "fire",
    "collapse", "collapsed", "sinkhole", "open manhole", "gas leak",
    "fatal", "death", "serious injury", "hospital entrance blocked",
    "major flood", "flooded house", "sewage entering home",
]

_SAFETY_KEYWORDS = {
    "pothole": "Road hazard risk",
    "deep hole": "Vehicle/pedestrian fall risk",
    "accident": "Accident risk",
    "crash": "Collision risk",
    "slip": "Slip hazard",
    "slippery": "Slip hazard",
    "rainwater": "Water accumulation",
    "waterlog": "Waterlogging hazard",
    "flood": "Flooding risk",
    "dark": "Low visibility / night safety risk",
    "no light": "Low visibility / night safety risk",
    "pitch dark": "Nighttime safety risk",
    "broken streetlight": "Reduced nighttime visibility",
    "open drain": "Open drainage fall hazard",
    "manhole": "Open manhole danger",
    "sewage": "Public health / sanitation hazard",
    "garbage": "Waste accumulation",
    "smell": "Sanitation / odor nuisance",
    "foul": "Public health / odor concern",
    "mosquito": "Vector-borne disease risk",
    "contaminated": "Water contamination risk",
    "dirty water": "Potable water safety risk",
    "pipe burst": "Infrastructure water burst",
    "leak": "Water loss / surface slickness",
    "children": "Vulnerable group exposure",
    "school": "High-footfall school zone",
    "hospital": "Emergency access zone",
    "market": "High-footfall public area",
    "elderly": "Vulnerable group exposure",
    "wheelchair": "Accessibility barrier",
    "traffic": "Traffic disruption",
    "blocked": "Access obstruction",
    "overflow": "Overflow hazard",
}

_SEVERITY_HIGH = [
    "very large", "huge", "deep", "severe", "urgent", "emergency",
    "dangerous", "burst", "gushing", "overflowing", "days", "weeks",
    "completely dark", "entire street", "main road", "heavy",
]

_SEVERITY_LOW = [
    "minor", "small", "slight", "tiny", "occasionally", "cosmetic",
]


def calculate_priority(complaint_data: dict) -> dict:
    """
    Evaluate complaint data using transparent scoring rules.

    Expected keys in complaint_data:
      - title (str, optional)
      - description (str)
      - category (str, optional)
      - location_text (str, optional)
    """
    title = (complaint_data.get("title") or "").strip()
    description = (complaint_data.get("description") or "").strip()
    category = (complaint_data.get("category") or "Other").strip()
    location_text = (complaint_data.get("location_text") or "").strip()

    combined = f"{title} {description} {location_text}".lower()

    score = 20  # Base score (Medium threshold starts at 35)
    reasons = []
    safety_indicators = []

    # 1. Critical hazard check
    critical_hits = [kw for kw in _CRITICAL_KEYWORDS if kw in combined]
    if critical_hits:
        score += 65
        reasons.append(
            f"Contains critical safety phrase(s): {', '.join(critical_hits[:3])}."
        )
        for kw in critical_hits[:3]:
            safety_indicators.append(f"Critical hazard: {kw}")

    # 2. Safety & public health indicators
    matched_safety = []
    for kw, label in _SAFETY_KEYWORDS.items():
        if kw in combined and label not in safety_indicators:
            safety_indicators.append(label)
            matched_safety.append(kw)
    if matched_safety:
        score += min(35, len(matched_safety) * 9)
        reasons.append(
            f"Detected {len(matched_safety)} safety/public-impact indicator(s)."
        )

    # 3. Severity modifiers
    high_hits = [kw for kw in _SEVERITY_HIGH if kw in combined]
    if high_hits:
        score += min(20, len(high_hits) * 8)
        reasons.append(f"Severity cues reported: {', '.join(high_hits[:3])}.")

    low_hits = [kw for kw in _SEVERITY_LOW if kw in combined]
    if low_hits and not critical_hits:
        score -= 12
        reasons.append(f"Minor severity terms noted: {', '.join(low_hits[:2])}.")

    # 4. Category baseline adjustment (safety-sensitive categories get modest boost)
    if category in ("Drainage & Sanitation", "Water Leakage", "Road Damage", "Broken Streetlight"):
        score += 8

    # Map numeric score to priority band
    score = max(0, min(100, score))
    if score >= 80 or critical_hits:
        priority = "Critical"
    elif score >= 52:
        priority = "High"
    elif score >= 28:
        priority = "Medium"
    else:
        priority = "Low"

    if not reasons:
        reasons.append("Assigned default priority based on category and limited severity cues.")

    # Friendly concise reason sentence
    recommendation_reason = " ".join(reasons)
    if not safety_indicators:
        safety_indicators = ["No explicit safety hazard terms detected (admin review recommended)"]

    return {
        "priority": priority,
        "score": score,
        "safety_indicators": safety_indicators[:6],
        "recommendation_reason": recommendation_reason,
        "requires_admin_review": True,
    }
