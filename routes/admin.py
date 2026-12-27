"""
Admin dashboard, pending approvals, case management, department directory,
Google Maps view, analytics, and audit logs.
Every route strictly requires administrator authorization.
"""
import csv
import io
from collections import Counter
from functools import wraps
from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import case
from extensions import db
from models import (
    AIAnalysis,
    ActivityLog,
    COMPLAINT_STATUSES,
    Complaint,
    ComplaintHistory,
    Department,
    ISSUE_CATEGORIES,
    Notification,
    PRIORITY_LEVELS,
    RelatedComplaint,
)
from services.agent_service import create_civic_case
from services.department_service import get_active_departments, recommend_department

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def admin_required(view):
    """Ensure only authenticated administrators can access admin views."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@admin_bp.route("/")
@admin_required
def overview_redirect():
    return redirect(url_for("admin.overview"))


@admin_bp.route("/dashboard")
@admin_required
def overview():
    all_complaints = Complaint.query.order_by(Complaint.created_at.desc()).all()

    stats = {
        "total": len(all_complaints),
        "pending_review": sum(1 for c in all_complaints if c.status in ("Submitted", "Under Review")),
        "high_priority": sum(1 for c in all_complaints if c.priority in ("High", "Critical")),
        "in_progress": sum(1 for c in all_complaints if c.status in ("Approved", "Assigned", "In Progress")),
        "resolved": sum(1 for c in all_complaints if c.status == "Resolved"),
        "pending_duplicates": RelatedComplaint.query.filter_by(reviewed_by_admin=False).count(),
    }

    cat_counts = Counter(c.category for c in all_complaints)
    status_counts = Counter(c.status for c in all_complaints)
    prio_counts = Counter(c.priority for c in all_complaints)

    chart_data = {
        "categories": {"labels": list(cat_counts.keys()), "values": list(cat_counts.values())},
        "statuses": {
            "labels": [s for s in COMPLAINT_STATUSES if status_counts.get(s, 0) > 0] or ["No Data"],
            "values": [status_counts.get(s, 0) for s in COMPLAINT_STATUSES if status_counts.get(s, 0) > 0] or [0],
        },
        "priorities": {
            "labels": PRIORITY_LEVELS,
            "values": [prio_counts.get(p, 0) for p in PRIORITY_LEVELS],
        },
    }

    recent_complaints = all_complaints[:8]
    map_complaints = [c.to_map_dict() for c in all_complaints if c.has_coordinates]
    return render_template(
        "admin/overview.html",
        stats=stats,
        recent_complaints=recent_complaints,
        chart_data=chart_data,
        map_complaints=map_complaints,
    )


@admin_bp.route("/pending")
@admin_required
def pending_approvals():
    """Dedicated queue of complaints awaiting human admin approval."""
    pending = (
        Complaint.query.filter(Complaint.status.in_(("Submitted", "Under Review")))
        .order_by(
            case(
                (Complaint.priority == "Critical", 1),
                (Complaint.priority == "High", 2),
                (Complaint.priority == "Medium", 3),
                else_=4,
            ),
            Complaint.created_at.asc(),
        )
        .all()
    )
    departments = get_active_departments()
    suggested_map = {
        c.id: (
            c.latest_analysis.recommended_department
            if c.latest_analysis
            else recommend_department(c.category)["department"]
        )
        for c in pending
    }
    return render_template(
        "admin/pending.html",
        complaints=pending,
        departments=departments,
        suggested_map=suggested_map,
        priorities=PRIORITY_LEVELS,
    )


@admin_bp.route("/complaints")
@admin_required
def complaints_list():
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    priority = request.args.get("priority", "").strip()
    status = request.args.get("status", "").strip()
    sort_by = request.args.get("sort", "newest").strip()

    query = Complaint.query
    if search:
        like_term = f"%{search}%"
        query = query.filter(
            db.or_(
                Complaint.complaint_code.ilike(like_term),
                Complaint.title.ilike(like_term),
                Complaint.location_text.ilike(like_term),
            )
        )
    if category:
        query = query.filter_by(category=category)
    if priority:
        query = query.filter_by(priority=priority)
    if status:
        query = query.filter_by(status=status)

    if sort_by == "oldest":
        query = query.order_by(Complaint.created_at.asc())
    elif sort_by == "priority":
        query = query.order_by(
            case(
                (Complaint.priority == "Critical", 1),
                (Complaint.priority == "High", 2),
                (Complaint.priority == "Medium", 3),
                else_=4,
            ),
            Complaint.created_at.desc(),
        )
    elif sort_by == "status":
        query = query.order_by(Complaint.status.asc(), Complaint.created_at.desc())
    else:
        sort_by = "newest"
        query = query.order_by(Complaint.created_at.desc())

    complaints = query.all()
    return render_template(
        "admin/complaints.html",
        complaints=complaints,
        search=search,
        selected_category=category,
        selected_priority=priority,
        selected_status=status,
        selected_sort=sort_by,
        categories=ISSUE_CATEGORIES,
        priorities=PRIORITY_LEVELS,
        statuses=COMPLAINT_STATUSES,
    )


@admin_bp.route("/complaints/<int:complaint_id>")
@admin_required
def complaint_detail(complaint_id: int):
    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        abort(404)

    latest_ai = complaint.latest_analysis
    departments = get_active_departments()
    suggested_dept = (
        latest_ai.recommended_department
        if latest_ai
        else recommend_department(complaint.category)["department"]
    )
    related_links = complaint.related_links.all()
    history = complaint.history_entries.all()

    return render_template(
        "admin/complaint_detail.html",
        complaint=complaint,
        latest_ai=latest_ai,
        departments=departments,
        suggested_dept=suggested_dept,
        priorities=PRIORITY_LEVELS,
        statuses=COMPLAINT_STATUSES,
        related_links=related_links,
        history=history,
    )


@admin_bp.route("/complaints/<int:complaint_id>/approve", methods=["POST"])
@admin_required
def approve_complaint(complaint_id: int):
    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        abort(404)

    department = request.form.get("department", "").strip()
    priority = request.form.get("priority", "").strip()
    remarks = request.form.get("remarks", "").strip()
    return_to = request.form.get("return_to", "").strip()

    if priority not in PRIORITY_LEVELS:
        priority = complaint.priority

    result = create_civic_case(
        complaint_id=complaint.id,
        admin_user_id=current_user.id,
        department=department or None,
        priority=priority,
        remarks=remarks or None,
    )

    if not result.get("success"):
        flash(result.get("error", "Unable to approve complaint."), "danger")
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint.id))

    if complaint.latest_analysis:
        complaint.latest_analysis.approved_by_admin = True
        db.session.commit()

    flash(
        f"Approved under {result['case_number']} and assigned to {result['assigned_department']} (simulated internal routing).",
        "success",
    )
    if return_to == "pending":
        return redirect(url_for("admin.pending_approvals"))
    return redirect(url_for("admin.complaint_detail", complaint_id=complaint.id))


@admin_bp.route("/complaints/<int:complaint_id>/update", methods=["POST"])
@admin_required
def update_complaint(complaint_id: int):
    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        abort(404)

    new_status = request.form.get("status", "").strip()
    new_priority = request.form.get("priority", "").strip()
    new_dept = request.form.get("department", "").strip()
    remarks = request.form.get("remarks", "").strip()

    if new_status not in COMPLAINT_STATUSES:
        flash("Invalid complaint status.", "danger")
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint.id))
    if new_priority not in PRIORITY_LEVELS:
        new_priority = complaint.priority

    old_status = complaint.status
    complaint.status = new_status
    complaint.priority = new_priority
    if new_dept:
        complaint.assigned_department = new_dept
    if complaint.civic_case:
        complaint.civic_case.status = new_status
        complaint.civic_case.priority = new_priority
        if new_dept:
            complaint.civic_case.assigned_department = new_dept

    detail_note = remarks or f"Updated by admin: status={new_status}, priority={new_priority}, department={complaint.assigned_department or 'Unassigned'}."
    db.session.add(
        ComplaintHistory(
            complaint_id=complaint.id,
            old_status=old_status,
            new_status=new_status,
            remarks=detail_note,
            updated_by=current_user.id,
        )
    )
    db.session.add(
        Notification(
            user_id=complaint.user_id,
            complaint_id=complaint.id,
            title=f"Status Update ({complaint.complaint_code})",
            message=f"Status changed from '{old_status}' to '{new_status}'. {detail_note}",
            level="success" if new_status == "Resolved" else "info",
        )
    )
    db.session.add(
        ActivityLog(
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            action="UPDATE_COMPLAINT",
            target_type="Complaint",
            target_id=complaint.complaint_code,
            details=f"{old_status} -> {new_status} | {new_priority} | {complaint.assigned_department or 'None'}",
        )
    )
    db.session.commit()

    flash(f"Complaint {complaint.complaint_code} updated to '{new_status}'.", "success")
    return redirect(url_for("admin.complaint_detail", complaint_id=complaint.id))


@admin_bp.route("/complaints/<int:complaint_id>/reject", methods=["POST"])
@admin_required
def reject_complaint(complaint_id: int):
    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        abort(404)

    reason = request.form.get("reason", "").strip()
    return_to = request.form.get("return_to", "").strip()
    if len(reason) < 5:
        flash("Please provide a brief rejection reason (at least 5 characters).", "danger")
        if return_to == "pending":
            return redirect(url_for("admin.pending_approvals"))
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint.id))

    old_status = complaint.status
    complaint.status = "Rejected"
    complaint.rejection_reason = reason

    db.session.add(
        ComplaintHistory(
            complaint_id=complaint.id,
            old_status=old_status,
            new_status="Rejected",
            remarks=f"Rejected: {reason}",
            updated_by=current_user.id,
        )
    )
    db.session.add(
        Notification(
            user_id=complaint.user_id,
            complaint_id=complaint.id,
            title=f"Complaint Rejected ({complaint.complaint_code})",
            message=f"Your complaint was rejected by an administrator. Reason: {reason}",
            level="danger",
        )
    )
    db.session.add(
        ActivityLog(
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            action="REJECT_COMPLAINT",
            target_type="Complaint",
            target_id=complaint.complaint_code,
            details=f"Reason: {reason}",
        )
    )
    db.session.commit()

    flash(f"Complaint {complaint.complaint_code} marked as Rejected.", "warning")
    if return_to == "pending":
        return redirect(url_for("admin.pending_approvals"))
    return redirect(url_for("admin.complaint_detail", complaint_id=complaint.id))


@admin_bp.route("/related/<int:link_id>/decision", methods=["POST"])
@admin_required
def decide_related(link_id: int):
    link = db.session.get(RelatedComplaint, link_id)
    if not link:
        abort(404)

    decision = request.form.get("decision", "").strip()
    if decision not in ("confirmed_duplicate", "not_duplicate"):
        flash("Invalid duplicate review decision.", "danger")
        return redirect(url_for("admin.complaint_detail", complaint_id=link.complaint_id))

    link.reviewed_by_admin = True
    link.admin_decision = decision

    source = link.source_complaint
    related = link.related_complaint

    if decision == "confirmed_duplicate" and related and related.civic_case and not source.case_id:
        source.case_id = related.civic_case.id
        source.assigned_department = related.civic_case.assigned_department

    db.session.add(
        ActivityLog(
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            action="REVIEW_DUPLICATE",
            target_type="RelatedComplaint",
            target_id=f"{source.complaint_code}<->{related.complaint_code if related else link.related_complaint_id}",
            details=f"Decision: {decision} (both original complaints preserved)",
        )
    )
    db.session.commit()

    flash("Duplicate relationship review saved. Both original complaints remain preserved.", "success")
    return redirect(url_for("admin.complaint_detail", complaint_id=link.complaint_id))


@admin_bp.route("/ai-analysis")
@admin_required
def ai_analysis_hub():
    analyses = AIAnalysis.query.order_by(AIAnalysis.created_at.desc()).limit(100).all()
    gemini_count = sum(1 for a in analyses if a.analysis_provider.startswith("gemini:"))
    fallback_count = len(analyses) - gemini_count
    avg_conf = round(sum(a.confidence for a in analyses) / len(analyses), 2) if analyses else 0.0
    return render_template(
        "admin/ai_analysis.html",
        analyses=analyses,
        gemini_count=gemini_count,
        fallback_count=fallback_count,
        avg_conf=avg_conf,
    )


@admin_bp.route("/departments", methods=["GET", "POST"])
@admin_required
def departments():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        email = request.form.get("contact_email", "").strip()
        selected_cats = request.form.getlist("supported_categories")

        if not name:
            flash("Department name is required.", "danger")
        elif Department.query.filter_by(name=name).first():
            flash("A department with that name already exists.", "warning")
        else:
            dept = Department(
                name=name,
                description=description or "Simulated municipal department.",
                contact_email=email or None,
                active=True,
            )
            dept.set_supported_categories(selected_cats or ["Other"])
            db.session.add(dept)
            db.session.add(
                ActivityLog(
                    actor_id=current_user.id,
                    actor_name=current_user.full_name,
                    action="ADD_DEPARTMENT",
                    target_type="Department",
                    target_id=name,
                    details=f"Categories: {', '.join(selected_cats or ['Other'])}",
                )
            )
            db.session.commit()
            flash(f"Department '{name}' added to directory.", "success")
        return redirect(url_for("admin.departments"))

    all_depts = Department.query.order_by(Department.name.asc()).all()
    dept_counts = {
        d.name: Complaint.query.filter_by(assigned_department=d.name).count()
        for d in all_depts
    }
    return render_template(
        "admin/departments.html",
        departments=all_depts,
        dept_counts=dept_counts,
        categories=ISSUE_CATEGORIES,
    )


@admin_bp.route("/departments/<int:dept_id>/toggle", methods=["POST"])
@admin_required
def toggle_department(dept_id: int):
    dept = db.session.get(Department, dept_id)
    if not dept:
        abort(404)
    dept.active = not dept.active
    db.session.commit()
    flash(f"Department '{dept.name}' is now {'Active' if dept.active else 'Inactive'}.", "info")
    return redirect(url_for("admin.departments"))


@admin_bp.route("/map")
@admin_required
def map_view():
    complaints = Complaint.query.order_by(Complaint.created_at.desc()).all()
    markers = [c.to_map_dict() for c in complaints if c.has_coordinates]
    unmapped = [c for c in complaints if not c.has_coordinates]
    return render_template("admin/map_view.html", markers=markers, unmapped=unmapped)


@admin_bp.route("/api/map-data")
@admin_required
def map_data():
    complaints = Complaint.query.order_by(Complaint.created_at.desc()).all()
    return jsonify([c.to_map_dict() for c in complaints if c.has_coordinates])


@admin_bp.route("/analytics")
@admin_required
def analytics():
    all_complaints = Complaint.query.all()
    cat_counts = Counter(c.category for c in all_complaints)
    status_counts = Counter(c.status for c in all_complaints)
    prio_counts = Counter(c.priority for c in all_complaints)
    dept_counts = Counter(c.assigned_department or "Unassigned" for c in all_complaints)

    total = len(all_complaints)
    resolved = status_counts.get("Resolved", 0)
    resolution_rate = round((resolved / total) * 100, 1) if total else 0.0

    chart_data = {
        "categories": {"labels": list(cat_counts.keys()), "values": list(cat_counts.values())},
        "statuses": {"labels": COMPLAINT_STATUSES, "values": [status_counts.get(s, 0) for s in COMPLAINT_STATUSES]},
        "priorities": {"labels": PRIORITY_LEVELS, "values": [prio_counts.get(p, 0) for p in PRIORITY_LEVELS]},
        "departments": {"labels": list(dept_counts.keys()), "values": list(dept_counts.values())},
    }
    return render_template(
        "admin/analytics.html",
        total=total,
        resolved=resolved,
        resolution_rate=resolution_rate,
        pending=sum(status_counts.get(s, 0) for s in ("Submitted", "Under Review")),
        high_prio=sum(prio_counts.get(p, 0) for p in ("High", "Critical")),
        chart_data=chart_data,
    )


@admin_bp.route("/analytics/export")
@admin_required
def export_csv():
    complaints = Complaint.query.order_by(Complaint.created_at.desc()).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Complaint ID", "Title", "Category", "Priority", "Status", "Department", "Location", "Created At"])
    for c in complaints:
        writer.writerow([
            c.complaint_code,
            c.title,
            c.category,
            c.priority,
            c.status,
            c.assigned_department or "Pending",
            c.location_text,
            c.created_at.strftime("%Y-%m-%d %H:%M"),
        ])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=civicsignal_complaints_export.csv"},
    )


@admin_bp.route("/logs")
@admin_required
def logs():
    entries = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(200).all()
    return render_template("admin/logs.html", logs=entries)
