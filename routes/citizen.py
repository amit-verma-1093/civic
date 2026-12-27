"""
Citizen portal routes: dashboard, my complaints (search/filter), notifications, and profile.
All routes strictly enforce citizen role and scope data to the logged-in user.
"""
from functools import wraps
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from extensions import db
from forms import ProfileUpdateForm
from models import (
    COMPLAINT_STATUSES,
    Complaint,
    ComplaintHistory,
    ISSUE_CATEGORIES,
    Notification,
)

citizen_bp = Blueprint("citizen", __name__)


def citizen_required(view):
    """Ensure only citizen accounts can access citizen-only portal pages."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.is_admin:
            flash("Administrators must use the Admin Console instead of citizen-only pages.", "info")
            return redirect(url_for("admin.overview"))
        return view(*args, **kwargs)
    return wrapped


# Backwards-compatible redirects for older short URLs
@citizen_bp.route("/dashboard")
@login_required
def dashboard_redirect():
    if current_user.is_admin:
        return redirect(url_for("admin.overview"))
    return redirect(url_for("citizen.dashboard"))


@citizen_bp.route("/my-complaints")
@login_required
def my_complaints_redirect():
    if current_user.is_admin:
        return redirect(url_for("admin.complaints_list"))
    return redirect(url_for("citizen.my_complaints"))


@citizen_bp.route("/notifications")
@login_required
def notifications_redirect():
    if current_user.is_admin:
        return redirect(url_for("admin.overview"))
    return redirect(url_for("citizen.notifications"))


@citizen_bp.route("/profile")
@login_required
def profile_redirect():
    if current_user.is_admin:
        return redirect(url_for("admin.overview"))
    return redirect(url_for("citizen.profile"))


@citizen_bp.route("/citizen/dashboard")
@citizen_required
def dashboard():
    my_complaints = (
        Complaint.query.filter_by(user_id=current_user.id)
        .order_by(Complaint.created_at.desc())
        .all()
    )

    stats = {
        "total": len(my_complaints),
        "pending": sum(1 for c in my_complaints if c.status in ("Submitted", "Under Review")),
        "in_progress": sum(1 for c in my_complaints if c.status in ("Approved", "Assigned", "In Progress")),
        "resolved": sum(1 for c in my_complaints if c.status == "Resolved"),
    }

    recent_complaints = my_complaints[:6]
    notifications = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(5)
        .all()
    )
    unread_count = Notification.query.filter_by(
        user_id=current_user.id, is_read=False
    ).count()

    my_ids = [c.id for c in my_complaints]
    recent_updates = []
    if my_ids:
        recent_updates = (
            ComplaintHistory.query.filter(ComplaintHistory.complaint_id.in_(my_ids))
            .order_by(ComplaintHistory.created_at.desc())
            .limit(6)
            .all()
        )

    return render_template(
        "citizen/dashboard.html",
        stats=stats,
        recent_complaints=recent_complaints,
        notifications=notifications,
        unread_count=unread_count,
        recent_updates=recent_updates,
    )


@citizen_bp.route("/citizen/complaints")
@citizen_required
def my_complaints():
    search = request.args.get("q", "").strip()
    category_filter = request.args.get("category", "").strip()
    status_filter = request.args.get("status", "").strip()
    view_mode = request.args.get("view", "table").strip()

    query = Complaint.query.filter_by(user_id=current_user.id)
    if search:
        like_term = f"%{search}%"
        query = query.filter(
            db.or_(
                Complaint.complaint_code.ilike(like_term),
                Complaint.title.ilike(like_term),
                Complaint.location_text.ilike(like_term),
            )
        )
    if category_filter:
        query = query.filter_by(category=category_filter)
    if status_filter:
        query = query.filter_by(status=status_filter)

    complaints = query.order_by(Complaint.created_at.desc()).all()
    return render_template(
        "citizen/my_complaints.html",
        complaints=complaints,
        search=search,
        category_filter=category_filter,
        status_filter=status_filter,
        view_mode=view_mode,
        categories=ISSUE_CATEGORIES,
        statuses=COMPLAINT_STATUSES,
    )


@citizen_bp.route("/citizen/notifications")
@citizen_required
def notifications():
    items = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .all()
    )
    return render_template("citizen/notifications.html", notifications=items)


@citizen_bp.route("/citizen/notifications/mark-all-read", methods=["POST"])
@citizen_required
def mark_all_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update(
        {"is_read": True}
    )
    db.session.commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("citizen.notifications"))


@citizen_bp.route("/citizen/notifications/<int:notif_id>/read", methods=["POST"])
@citizen_required
def mark_read(notif_id: int):
    notif = Notification.query.filter_by(id=notif_id, user_id=current_user.id).first_or_404()
    notif.is_read = True
    db.session.commit()
    if notif.complaint_id:
        return redirect(url_for("complaints.detail", complaint_id=notif.complaint_id))
    return redirect(url_for("citizen.notifications"))


@citizen_bp.route("/citizen/profile", methods=["GET", "POST"])
@citizen_required
def profile():
    form = ProfileUpdateForm(obj=current_user)
    if form.validate_on_submit():
        current_user.full_name = form.full_name.data.strip()
        current_user.phone = (form.phone.data or "").strip() or None
        db.session.commit()
        flash("Your profile has been updated.", "success")
        return redirect(url_for("citizen.profile"))

    complaint_count = Complaint.query.filter_by(user_id=current_user.id).count()
    return render_template("citizen/profile.html", form=form, complaint_count=complaint_count)
