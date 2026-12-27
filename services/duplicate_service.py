"""
Related / potentially duplicate complaint detection service.

Uses TF-IDF cosine similarity (scikit-learn when installed, with a pure-Python
token cosine fallback) combined with category matching and Haversine distance
when GPS coordinates exist. Never deletes or merges reports automatically.
"""
import math
import re
from collections import Counter
from flask import current_app
from extensions import db
from models import Complaint, RelatedComplaint
from services.location_service import haversine_distance_meters, is_valid_coordinates

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity as sk_cosine_similarity

    HAS_SKLEARN = True
except Exception:
    HAS_SKLEARN = False


_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "there", "here",
    "have", "has", "was", "were", "are", "been", "very", "our", "your",
    "near", "about", "into", "their", "they", "them", "people", "may",
    "can", "will", "not", "but", "also", "some", "inside", "outside",
}


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]{3,}", (text or "").lower())
    return [t for t in tokens if t not in _STOPWORDS]


def _pure_python_cosine(text_a: str, text_b: str) -> float:
    vec_a = Counter(_tokenize(text_a))
    vec_b = Counter(_tokenize(text_b))
    if not vec_a or not vec_b:
        return 0.0
    common = set(vec_a) & set(vec_b)
    dot = sum(vec_a[t] * vec_b[t] for t in common)
    mag_a = math.sqrt(sum(v * v for v in vec_a.values()))
    mag_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)


def compute_text_similarities(query_text: str, candidate_texts: list[str]) -> list[float]:
    """Compute cosine similarity between query_text and each candidate text."""
    if not query_text.strip() or not candidate_texts:
        return [0.0] * len(candidate_texts)

    if HAS_SKLEARN:
        try:
            corpus = [query_text] + candidate_texts
            vectorizer = TfidfVectorizer(
                stop_words="english",
                ngram_range=(1, 2),
                sublinear_tf=True,
            )
            matrix = vectorizer.fit_transform(corpus)
            sims = sk_cosine_similarity(matrix[0:1], matrix[1:]).flatten()
            return [float(s) for s in sims]
        except Exception:
            pass

    return [_pure_python_cosine(query_text, cand) for cand in candidate_texts]


def find_similar_reports(
    complaint_id: int | None = None,
    title: str = "",
    description: str = "",
    category: str = "",
    location_text: str = "",
    latitude: float | None = None,
    longitude: float | None = None,
    threshold: float | None = None,
    max_distance_meters: float | None = None,
    limit: int = 5,
) -> list[dict]:
    """
    Search existing complaints for potentially related reports.
    Returns privacy-safe metadata (no citizen email/phone/name exposed).
    """
    if complaint_id is not None:
        source = db.session.get(Complaint, int(complaint_id))
        if source:
            title = title or source.title
            description = description or source.original_description
            category = category or source.category
            location_text = location_text or source.location_text
            if latitude is None and source.latitude is not None:
                latitude = source.latitude
            if longitude is None and source.longitude is not None:
                longitude = source.longitude

    sim_threshold = (
        threshold
        if threshold is not None
        else current_app.config.get("DUPLICATE_SIMILARITY_THRESHOLD", 0.35)
    )
    dist_threshold = (
        max_distance_meters
        if max_distance_meters is not None
        else current_app.config.get("DUPLICATE_DISTANCE_METERS", 500.0)
    )

    query_text = f"{title} {description} {location_text}".strip()
    if not query_text:
        return []

    query_obj = Complaint.query
    if complaint_id is not None:
        query_obj = query_obj.filter(Complaint.id != int(complaint_id))
    candidates = query_obj.order_by(Complaint.created_at.desc()).limit(250).all()
    if not candidates:
        return []

    candidate_texts = [
        f"{c.title} {c.original_description} {c.location_text}" for c in candidates
    ]
    text_sims = compute_text_similarities(query_text, candidate_texts)

    # Also compute lightweight lexical overlap so short paraphrases like
    # "pothole near market" vs "deep hole near market" surface reliably
    synonym_groups = [
        {"pothole", "hole", "crater", "pit", "bumpy", "broken road"},
        {"garbage", "trash", "waste", "dump", "litter", "rubbish"},
        {"water", "pipe", "leak", "leakage", "burst", "seepage"},
        {"streetlight", "light", "lamp", "dark", "pole"},
        {"drain", "drainage", "sewer", "sewage", "manhole", "overflow", "clogged"},
    ]

    def _expand_tokens(raw_text: str) -> set[str]:
        toks = set(_tokenize(raw_text))
        for idx, group in enumerate(synonym_groups):
            if toks & group:
                toks.add(f"__syn_{idx}__")
        return toks

    q_expanded = _expand_tokens(f"{title} {description}")
    has_query_coords = is_valid_coordinates(latitude, longitude)

    matches = []
    for cand, text_sim in zip(candidates, text_sims):
        c_expanded = _expand_tokens(f"{cand.title} {cand.original_description}")
        if q_expanded and c_expanded:
            overlap = len(q_expanded & c_expanded) / max(1, min(len(q_expanded), len(c_expanded)))
        else:
            overlap = 0.0

        # Blend cosine similarity and semantic keyword overlap
        combined_score = max(text_sim, 0.55 * text_sim + 0.45 * overlap)

        # Modest boost for matching category
        same_category = bool(category and cand.category.lower() == category.lower())
        if same_category:
            combined_score = min(1.0, combined_score + 0.08)

        distance_m = None
        if has_query_coords and cand.has_coordinates:
            distance_m = haversine_distance_meters(
                float(latitude), float(longitude), cand.latitude, cand.longitude
            )
            if distance_m <= dist_threshold:
                combined_score = min(1.0, combined_score + 0.15)
            elif distance_m > dist_threshold * 6 and text_sim < 0.75:
                # Far apart geographically -> down-weight similarity
                combined_score *= 0.65

        is_potential_match = combined_score >= sim_threshold or (
            same_category and distance_m is not None and distance_m <= dist_threshold
        )
        if not is_potential_match:
            continue

        reasons = []
        if text_sim >= 0.25 or overlap >= 0.4:
            reasons.append("Similar issue description")
        if same_category:
            reasons.append(f"Same category ({cand.category})")
        if distance_m is not None and distance_m <= dist_threshold:
            reasons.append(f"Within {int(distance_m)}m proximity")

        matches.append(
            {
                "complaint_id": cand.id,
                "complaint_code": cand.complaint_code,
                "title": cand.title,
                "category": cand.category,
                "location_text": cand.location_text,
                "status": cand.status,
                "priority": cand.priority,
                "similarity_score": round(combined_score, 2),
                "distance_meters": distance_m,
                "match_reason": " · ".join(reasons) if reasons else "Potential overlap detected",
                "created_at": cand.created_at.strftime("%Y-%m-%d"),
                "similarity_method": "tfidf-cosine" if HAS_SKLEARN else "token-cosine",
            }
        )

    matches.sort(key=lambda m: m["similarity_score"], reverse=True)
    return matches[:limit]


def persist_related_links(complaint: Complaint) -> list[dict]:
    """
    Detect and record potential duplicate links for a saved complaint.
    Never removes or hides any complaint.
    """
    matches = find_similar_reports(
        complaint_id=complaint.id,
        title=complaint.title,
        description=complaint.original_description,
        category=complaint.category,
        location_text=complaint.location_text,
        latitude=complaint.latitude,
        longitude=complaint.longitude,
    )

    for m in matches:
        existing = RelatedComplaint.query.filter_by(
            complaint_id=complaint.id,
            related_complaint_id=m["complaint_id"],
        ).first()
        if not existing:
            link = RelatedComplaint(
                complaint_id=complaint.id,
                related_complaint_id=m["complaint_id"],
                similarity_score=m["similarity_score"],
                distance_meters=m["distance_meters"],
                reviewed_by_admin=False,
                admin_decision="pending",
            )
            db.session.add(link)

    return matches
