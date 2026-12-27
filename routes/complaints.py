"""
Complaint reporting, tracking, confirmation, and protected photo serving routes.
"""
import json
import os
from datetime import datetime, timezone
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from extensions import db
from forms import ComplaintForm
from models import (
    AIAnalysis,
    ActivityLog,
    Complaint,
    ComplaintHistory,
    ISSUE_CATEGORIES,
    Notification,
    PRIORITY_LEVELS,
)
from services.duplicate_service import persist_related_links
from services.file_service import save_complaint_photo
from services.location_service import is_valid_coordinates

complaints_bp = Blueprint("complaints", __name__)


def _generate_complaint_code() -> str:
    year = datetime.now(timezone.utc).year
    seq = Complaint.query.count() + 1
    while Complaint.query.filter_by(complaint_code=f"CMP-{year}-{seq:04d}").first():
        seq += 1
    return f"CMP-{year}-{seq:04d}"


# Legacy URL redirects
@complaints_bp.route("/report")
@login_required
def report_redirect():
    if current_user.is_admin:
        abort(403)
    return redirect(url_for("complaints.report"))


@complaints_bp.route("/complaints/<int:complaint_id>")
@login_required
def detail_redirect(complaint_id: int):
    if current_user.is_admin:
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint_id))
    return redirect(url_for("complaints.detail", complaint_id=complaint_id))


@complaints_bp.route("/complaints/<int:complaint_id>/confirmation")
@login_required
def confirmation_redirect(complaint_id: int):
    return redirect(url_for("complaints.confirmation", complaint_id=complaint_id))


@complaints_bp.route("/citizen/report", methods=["GET", "POST"])
@login_required
def report():
    # Admins cannot impersonate/submit citizen complaints via citizen-only endpoint
    if current_user.is_admin:
        abort(403)

    form = ComplaintForm()
    if form.validate_on_submit():
        saved_filename = None
        if form.photo.data and getattr(form.photo.data, "filename", ""):
            saved_filename, img_error = save_complaint_photo(
                form.photo.data,
                current_app.config["UPLOAD_FOLDER"],
                current_app.config["ALLOWED_IMAGE_EXTENSIONS"],
                current_app.config["MAX_CONTENT_LENGTH"],
            )
            if img_error:
                flash(img_error, "danger")
                return render_template("complaints/report.html", form=form), 400

        lat = form.latitude.data
        lng = form.longitude.data
        if not is_valid_coordinates(lat, lng):
            lat, lng = None, None

        ai_payload = None
        if form.ai_analysis_json.data:
            try:
                parsed = json.loads(form.ai_analysis_json.data)
                if isinstance(parsed, dict):
                    ai_payload = parsed
            except (json.JSONDecodeError, TypeError):
                ai_payload = None

        category = form.category.data
        if category not in ISSUE_CATEGORIES:
            category = "Other"

        recommended_priority = "Medium"
        if ai_payload and ai_payload.get("priority") in PRIORITY_LEVELS:
            recommended_priority = ai_payload["priority"]
        elif form.ai_priority.data in PRIORITY_LEVELS:
            recommended_priority = form.ai_priority.data

        structured_desc = (form.ai_structured_description.data or "").strip() or None
        if not structured_desc and ai_payload:
            structured_desc = ai_payload.get("structured_description")

        complaint = Complaint(
            complaint_code=_generate_complaint_code(),
            user_id=current_user.id,
            title=form.title.data.strip(),
            original_description=form.description.data.strip(),
            structured_description=structured_desc,
            category=category,
            image_path=saved_filename,
            location_text=form.location_text.data.strip(),
            latitude=lat,
            longitude=lng,
            priority=recommended_priority,
            status="Submitted",
            assigned_department=None,
        )
        db.session.add(complaint)
        db.session.flush()

        if ai_payload:
            analysis = AIAnalysis(
                complaint_id=complaint.id,
                identified_problem=str(ai_payload.get("identified_problem", "Reported civic issue"))[:250],
                normalized_title=str(ai_payload.get("normalized_title", complaint.title))[:175],
                structured_description=str(structured_desc or ai_payload.get("structured_description", ""))[:1200],
                suggested_category=ai_payload.get("category") if ai_payload.get("category") in ISSUE_CATEGORIES else category,
                extracted_location=ai_payload.get("extracted_location"),
                recommended_department=str(ai_payload.get("department", "Municipal Sanitation Department"))[:120],
                priority=recommended_priority,
                recommendation_reason=str(ai_payload.get("recommendation_reason", "AI-assisted recommendation pending admin review."))[:500],
                safety_indicators=json.dumps(ai_payload.get("safety_indicators", [])),
                missing_information=json.dumps(ai_payload.get("missing_information", [])),
                tool_trace=json.dumps(ai_payload.get("tool_trace", [])),
                confidence=float(ai_payload.get("confidence", 0.75) or 0.75),
                analysis_provider=str(ai_payload.get("analysis_provider", "rule-based-fallback"))[:80],
                approved_by_citizen=(form.ai_approved.data == "1"),
                approved_by_admin=False,
            )
            db.session.add(analysis)

        db.session.add(
            ComplaintHistory(
                complaint_id=complaint.id,
                old_status=None,
                new_status="Submitted",
                remarks="Complaint submitted by citizen. Awaiting administrator review before department routing.",
                updated_by=current_user.id,
            )
        )

        similar_matches = persist_related_links(complaint)
        if similar_matches:
            db.session.add(
                Notification(
                    user_id=current_user.id,
                    complaint_id=complaint.id,
                    title=f"Potentially Related Report Found ({complaint.complaint_code})",
                    message=(
                        f"{len(similar_matches)} potentially similar complaint(s) were detected nearby or "
                        "with matching text. Both reports are preserved for administrator review."
                    ),
                    level="warning",
                )
            )
        else:
            db.session.add(
                Notification(
                    user_id=current_user.id,
                    complaint_id=complaint.id,
                    title=f"Complaint Submitted ({complaint.complaint_code})",
                    message="Your report has been saved and queued for administrator review.",
                    level="success",
                )
            )

        db.session.add(
            ActivityLog(
                actor_id=current_user.id,
                actor_name=current_user.full_name,
                action="COMPLAINT_SUBMITTED",
                target_type="Complaint",
                target_id=complaint.complaint_code,
                details=f"Category: {complaint.category} | Priority rec: {complaint.priority} | Related: {len(similar_matches)}",
            )
        )
        db.session.commit()

        flash(f"Complaint {complaint.complaint_code} submitted successfully!", "success")
        return redirect(url_for("complaints.confirmation", complaint_id=complaint.id))

    return render_template("complaints/report.html", form=form)


@complaints_bp.route("/citizen/complaints/<int:complaint_id>/confirmation")
@login_required
def confirmation(complaint_id: int):
    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        abort(404)
    if complaint.user_id != current_user.id and not current_user.is_admin:
        abort(403)
    related_links = complaint.related_links.all()
    return render_template(
        "complaints/confirmation.html",
        complaint=complaint,
        related_links=related_links,
    )


@complaints_bp.route("/citizen/complaints/<int:complaint_id>")
@login_required
def detail(complaint_id: int):
    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        abort(404)
    if complaint.user_id != current_user.id and not current_user.is_admin:
        abort(403)

    if current_user.is_admin:
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint.id))

    latest_ai = complaint.latest_analysis
    history = complaint.history_entries.all()
    related_links = complaint.related_links.all()
    return render_template(
        "complaints/detail.html",
        complaint=complaint,
        latest_ai=latest_ai,
        history=history,
        related_links=related_links,
    )


@complaints_bp.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename: str):
    """Protected media serving route: owner or admin only."""
    safe_name = os.path.basename(filename)
    complaint = Complaint.query.filter_by(image_path=safe_name).first()
    if not complaint:
        abort(404)
    if complaint.user_id != current_user.id and not current_user.is_admin:
        abort(403)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], safe_name)
