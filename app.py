"""
CivicSignal AI - Application Factory & Entry Point.
Run locally on Windows (inside venv) with:
    python app.py
"""
import os
from pathlib import Path
from flask import Flask, render_template
from config import Config
from extensions import csrf, db, login_manager
from models import CATEGORY_DEPARTMENT_MAP, Department, Notification
from services.gemini_service import get_ai_status


def _seed_default_departments() -> None:
    """Ensure the configurable municipal department directory exists on first boot."""
    defaults = [
        {
            "name": "Road Maintenance Department",
            "description": "Handles potholes, damaged asphalt, footpaths, and road safety hazards (simulated).",
            "categories": ["Road Damage"],
            "email": "roads@civicsignal.demo",
        },
        {
            "name": "Municipal Sanitation Department",
            "description": "Handles garbage collection, waste dumping, bins, and street cleanliness (simulated).",
            "categories": ["Garbage Collection", "Other"],
            "email": "sanitation@civicsignal.demo",
        },
        {
            "name": "Water Supply Department",
            "description": "Handles water pipe bursts, leakages, and supply complaints (simulated).",
            "categories": ["Water Leakage"],
            "email": "water@civicsignal.demo",
        },
        {
            "name": "Electrical Maintenance Department",
            "description": "Handles broken streetlights, dark zones, and public lighting poles (simulated).",
            "categories": ["Broken Streetlight"],
            "email": "electrical@civicsignal.demo",
        },
        {
            "name": "Drainage Department",
            "description": "Handles clogged drains, waterlogging, sewage overflow, and manholes (simulated).",
            "categories": ["Drainage & Sanitation"],
            "email": "drainage@civicsignal.demo",
        },
    ]
    for item in defaults:
        if not Department.query.filter_by(name=item["name"]).first():
            dept = Department(
                name=item["name"],
                description=item["description"],
                contact_email=item["email"],
                active=True,
            )
            dept.set_supported_categories(item["categories"])
            db.session.add(dept)
    db.session.commit()


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Ensure required local folders exist
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    Path(app.config.get("INSTANCE_DIR", app.instance_path)).mkdir(parents=True, exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    # Register modular blueprints
    from routes.auth import auth_bp
    from routes.citizen import citizen_bp
    from routes.complaints import complaints_bp
    from routes.ai_routes import ai_bp
    from routes.admin import admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(citizen_bp)
    app.register_blueprint(complaints_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(admin_bp)

    # Global template context (NEVER passes GEMINI_API_KEY to templates!)
    @app.context_processor
    def inject_globals():
        from flask_login import current_user
        from models import Complaint

        unread = 0
        pending_approvals_count = 0
        if current_user.is_authenticated:
            try:
                if current_user.is_admin:
                    pending_approvals_count = Complaint.query.filter(
                        Complaint.status.in_(("Submitted", "Under Review"))
                    ).count()
                else:
                    unread = Notification.query.filter_by(
                        user_id=current_user.id, is_read=False
                    ).count()
            except Exception:
                unread = 0
                pending_approvals_count = 0

        maps_key = app.config.get("GOOGLE_MAPS_API_KEY", "")
        return {
            "ai_status": get_ai_status(),
            "google_maps_api_key": maps_key,
            "maps_configured": bool(maps_key),
            "default_map_lat": app.config.get("DEFAULT_MAP_LAT", 28.6139),
            "default_map_lng": app.config.get("DEFAULT_MAP_LNG", 77.2090),
            "default_map_zoom": app.config.get("DEFAULT_MAP_ZOOM", 12),
            "unread_notifications_count": unread,
            "pending_approvals_count": pending_approvals_count,
            "category_department_map": CATEGORY_DEPARTMENT_MAP,
        }

    # Friendly error pages
    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/error.html", code=403, title="Access Denied", message="You do not have permission to view this page."), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/error.html", code=404, title="Page Not Found", message="The requested page or complaint record could not be found."), 404

    @app.errorhandler(413)
    def payload_too_large(_err):
        return render_template("errors/error.html", code=413, title="File Too Large", message=f"Uploaded image exceeds the {app.config['MAX_UPLOAD_SIZE_MB']} MB limit."), 413

    with app.app_context():
        db.create_all()
        _seed_default_departments()

    return app


app = create_app()


if __name__ == "__main__":
    # Debug mode enabled only for local development
    debug_flag = os.getenv("FLASK_DEBUG", "1") == "1"
    app.run(host="127.0.0.1", port=5000, debug=debug_flag)
