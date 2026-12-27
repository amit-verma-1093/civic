"""
AI Complaint Analysis API routes.
All routes require authentication and CSRF protection; never expose API keys.
"""
import json
from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required
from extensions import db
from models import AIAnalysis, ActivityLog, Complaint, ISSUE_CATEGORIES
from services.gemini_service import analyze_complaint, get_ai_status
from services.location_service import is_valid_coordinates

ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")


@ai_bp.route("/status", methods=["GET"])
@login_required
def status():
    """Return safe, key-free Gemini/fallback configuration status."""
    return jsonify(get_ai_status())


@ai_bp.route("/analyze", methods=["POST"])
@login_required
def analyze_draft():
    """
    Analyze a draft complaint before submission.
    Returns structured JSON + tool execution trace + potentially similar reports.
    IMPORTANT: Does NOT create an official complaint or route a civic case.
    """
    data = request.get_json(silent=True) or {}
    description = (data.get("description") or "").strip()
    title = (data.get("title") or "").strip()
    category = (data.get("category") or "").strip()
    location_text = (data.get("location_text") or "").strip()
    has_photo = bool(data.get("has_photo", False))

    if len(description) < 8:
        return jsonify({
            "error": "Please write at least a brief description (8+ characters) before running AI analysis."
        }), 400

    lat = data.get("latitude")
    lng = data.get("longitude")
    if is_valid_coordinates(lat, lng):
        lat, lng = float(lat), float(lng)
    else:
        lat, lng = None, None

    result = analyze_complaint({
        "title": title,
        "description": description,
        "category": category,
        "location_text": location_text,
        "latitude": lat,
        "longitude": lng,
        "has_photo": has_photo,
    })

    db.session.add(
        ActivityLog(
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            action="AI_ANALYZE_DRAFT",
            target_type="Draft",
            target_id="pre-submit",
            details=f"Provider: {result['analysis_provider']} | Category: {result['category']} | Priority rec: {result['priority']}",
        )
    )
    db.session.commit()

    return jsonify(result)


@ai_bp.route("/reanalyze/<int:complaint_id>", methods=["POST"])
@login_required
def reanalyze_existing(complaint_id: int):
    """Allow complaint owner or admin to run a fresh AI analysis snapshot."""
    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        return jsonify({"error": "Complaint not found."}), 404
    if complaint.user_id != current_user.id and not current_user.is_admin:
        return jsonify({"error": "Unauthorized."}), 403

    result = analyze_complaint({
        "complaint_id": complaint.id,
        "title": complaint.title,
        "description": complaint.original_description,
        "category": complaint.category,
        "location_text": complaint.location_text,
        "latitude": complaint.latitude,
        "longitude": complaint.longitude,
        "has_photo": bool(complaint.image_path),
    })

    analysis = AIAnalysis(
        complaint_id=complaint.id,
        identified_problem=result["identified_problem"],
        normalized_title=result["normalized_title"],
        structured_description=result["structured_description"],
        suggested_category=result["category"] if result["category"] in ISSUE_CATEGORIES else complaint.category,
        extracted_location=result.get("extracted_location"),
        recommended_department=result["department"],
        priority=result["priority"],
        recommendation_reason=result["recommendation_reason"],
        safety_indicators=json.dumps(result["safety_indicators"]),
        missing_information=json.dumps(result["missing_information"]),
        tool_trace=json.dumps(result["tool_trace"]),
        confidence=result["confidence"],
        analysis_provider=result["analysis_provider"],
        approved_by_citizen=(complaint.user_id == current_user.id),
        approved_by_admin=False,
    )
    db.session.add(analysis)
    db.session.add(
        ActivityLog(
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            action="AI_REANALYZE",
            target_type="Complaint",
            target_id=complaint.complaint_code,
            details=f"Provider: {result['analysis_provider']} | Rec: {result['department']} / {result['priority']}",
        )
    )
    db.session.commit()

    return jsonify(result)
