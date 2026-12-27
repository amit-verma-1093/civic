"""
Authentication & public landing routes for CivicSignal AI.
Handles citizen registration, citizen/admin login, and logout.
"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from extensions import db
from forms import LoginForm, RegistrationForm
from models import ActivityLog, Notification, User

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/")
def index():
    """Public landing page highlighting CivicSignal AI's three portals."""
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for("admin.overview"))
        return redirect(url_for("citizen.dashboard"))
    return render_template("auth/landing.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("auth.index"))

    form = RegistrationForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        existing = User.query.filter_by(email=email).first()
        if existing:
            flash("An account with this email already exists. Please sign in.", "danger")
            return render_template("auth/register.html", form=form), 400

        user = User(
            full_name=form.full_name.data.strip(),
            email=email,
            phone=(form.phone.data or "").strip() or None,
            role="citizen",
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.flush()

        db.session.add(
            Notification(
                user_id=user.id,
                title="Welcome to CivicSignal AI",
                message=(
                    "Your citizen account is ready. Report civic problems with optional "
                    "photos, map locations, and AI-assisted structuring."
                ),
                level="info",
            )
        )
        db.session.add(
            ActivityLog(
                actor_id=user.id,
                actor_name=user.full_name,
                action="CITIZEN_REGISTERED",
                target_type="User",
                target_id=str(user.id),
                details="New citizen account created.",
            )
        )
        db.session.commit()

        login_user(user)
        flash("Account created successfully! Welcome to CivicSignal AI.", "success")
        return redirect(url_for("citizen.dashboard"))

    return render_template("auth/register.html", form=form)


def _handle_login(expected_role: str | None = None, template: str = "auth/login.html"):
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for("admin.overview"))
        return redirect(url_for("citizen.dashboard"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()

        if not user or not user.check_password(form.password.data):
            flash("Invalid email or password. Please try again.", "danger")
            return render_template(template, form=form, is_admin_portal=(expected_role == "admin")), 401

        if expected_role == "admin" and not user.is_admin:
            flash("This account does not have administrator privileges.", "danger")
            return render_template(template, form=form, is_admin_portal=True), 403

        login_user(user)
        db.session.add(
            ActivityLog(
                actor_id=user.id,
                actor_name=user.full_name,
                action="USER_LOGIN",
                target_type="User",
                target_id=str(user.id),
                details=f"Signed in ({user.role}).",
            )
        )
        db.session.commit()

        next_url = request.args.get("next", "")
        if next_url and next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(next_url)

        if user.is_admin:
            flash(f"Welcome back, {user.full_name} (Admin).", "success")
            return redirect(url_for("admin.overview"))

        flash(f"Welcome back, {user.full_name}!", "success")
        return redirect(url_for("citizen.dashboard"))

    return render_template(template, form=form, is_admin_portal=(expected_role == "admin"))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    return _handle_login(expected_role=None, template="auth/login.html")


@auth_bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    return _handle_login(expected_role="admin", template="auth/login.html")


@auth_bp.route("/logout", methods=["POST", "GET"])
@login_required
def logout():
    name = current_user.full_name
    user_id = current_user.id
    logout_user()
    db.session.add(
        ActivityLog(
            actor_id=user_id,
            actor_name=name,
            action="USER_LOGOUT",
            target_type="User",
            target_id=str(user_id),
            details="User signed out.",
        )
    )
    db.session.commit()
    flash("You have been signed out safely.", "info")
    return redirect(url_for("auth.login"))
