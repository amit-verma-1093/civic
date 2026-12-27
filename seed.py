"""
Safe demo database initializer for CivicSignal AI.

Creates:
- Demo Admin account (reads DEMO_ADMIN_EMAIL / DEMO_ADMIN_PASSWORD from .env)
- Demo Citizen account
- Clearly labelled sample civic complaints (including a realistic duplicate pair
  near City Market to demonstrate related-complaint detection right away!)

Run inside venv:
    python seed.py
"""
import os
from dotenv import load_dotenv
from app import create_app
from extensions import db
from models import (
    ActivityLog,
    CivicCase,
    Complaint,
    ComplaintHistory,
    Notification,
    User,
)
from services.duplicate_service import persist_related_links
from services.gemini_service import analyze_complaint

load_dotenv()


def run_seed():
    app = create_app()
    with app.app_context():
        admin_email = os.getenv("DEMO_ADMIN_EMAIL", "admin@civicsignal.demo").strip().lower()
        admin_password = os.getenv("DEMO_ADMIN_PASSWORD", "AdminDemo@2026!")
        admin_name = os.getenv("DEMO_ADMIN_NAME", "CivicSignal Administrator")

        admin = User.query.filter_by(email=admin_email).first()
        if not admin:
            admin = User(full_name=admin_name, email=admin_email, role="admin")
            admin.set_password(admin_password)
            db.session.add(admin)
            db.session.flush()
            print(f"[OK] Created demo admin: {admin_email}")
        else:
            print(f"[SKIP] Demo admin already exists: {admin_email}")

        citizen_email = "citizen@civicsignal.demo"
        citizen = User.query.filter_by(email=citizen_email).first()
        if not citizen:
            citizen = User(
                full_name="Aarav Sharma (Demo Citizen)",
                email=citizen_email,
                phone="+91-90000-00001",
                role="citizen",
            )
            citizen.set_password("CitizenDemo@2026!")
            db.session.add(citizen)
            db.session.flush()
            print(f"[OK] Created demo citizen: {citizen_email}")
        else:
            print(f"[SKIP] Demo citizen already exists: {citizen_email}")

        if Complaint.query.count() > 0:
            print("[SKIP] Complaints already seeded; keeping existing database intact.")
            db.session.commit()
            return

        samples = [
            {
                "code": "CMP-2026-0001",
                "title": "Large pothole near City Market",
                "description": (
                    "There is a very large pothole near City Market main entrance. "
                    "Rainwater collects inside it and commuters may meet with accidents."
                ),
                "category": "Road Damage",
                "location_text": "City Market Main Gate, Sector 4",
                "lat": 28.6152,
                "lng": 77.2098,
                "status": "Submitted",
                "department": None,
            },
            {
                "code": "CMP-2026-0002",
                "title": "Deep road hole close to City Market",
                "description": (
                    "The road has a deep hole near the market area. Two-wheelers slip "
                    "when water fills the crater during morning traffic."
                ),
                "category": "Road Damage",
                "location_text": "City Market Road, Opposite Bus Stop",
                "lat": 28.6156,
                "lng": 77.2102,
                "status": "Under Review",
                "department": None,
            },
            {
                "code": "CMP-2026-0003",
                "title": "Overflowing garbage bin near Green Park",
                "description": (
                    "Garbage has been piling up for four days near Green Park corner. "
                    "Foul smell and stray animals are creating a sanitation problem."
                ),
                "category": "Garbage Collection",
                "location_text": "Green Park Corner, Block B",
                "lat": 28.5597,
                "lng": 77.2069,
                "status": "Assigned",
                "department": "Municipal Sanitation Department",
            },
            {
                "code": "CMP-2026-0004",
                "title": "Broken streetlight on Station Road",
                "description": (
                    "Three streetlights are not working on Station Road near the school crossing. "
                    "The entire street is pitch dark at night and feels unsafe."
                ),
                "category": "Broken Streetlight",
                "location_text": "Station Road near Government School",
                "lat": 28.6328,
                "lng": 77.2197,
                "status": "In Progress",
                "department": "Electrical Maintenance Department",
            },
            {
                "code": "CMP-2026-0005",
                "title": "Clean drinking water pipe leaking",
                "description": (
                    "A water pipeline has been leaking continuously near Central Chowk for two days, "
                    "wasting drinking water and making the road slippery."
                ),
                "category": "Water Leakage",
                "location_text": "Central Chowk Junction",
                "lat": 28.6270,
                "lng": 77.2150,
                "status": "Resolved",
                "department": "Water Supply Department",
            },
        ]

        import json
        from models import AIAnalysis

        for idx, s in enumerate(samples, start=1):
            ai_res = analyze_complaint({
                "title": s["title"],
                "description": s["description"],
                "category": s["category"],
                "location_text": s["location_text"],
                "latitude": s["lat"],
                "longitude": s["lng"],
            })

            complaint = Complaint(
                complaint_code=s["code"],
                user_id=citizen.id,
                title=s["title"],
                original_description=s["description"],
                structured_description=ai_res["structured_description"],
                category=s["category"],
                location_text=s["location_text"],
                latitude=s["lat"],
                longitude=s["lng"],
                priority=ai_res["priority"],
                status=s["status"],
                assigned_department=s["department"],
            )
            db.session.add(complaint)
            db.session.flush()

            if s["department"] and s["status"] in ("Assigned", "In Progress", "Resolved"):
                cc = CivicCase(
                    case_number=f"CASE-2026-{idx:04d}",
                    assigned_department=s["department"],
                    priority=ai_res["priority"],
                    status=s["status"],
                    admin_notes="Demo seeded case (simulated internal assignment).",
                    approved_by=admin.id,
                )
                db.session.add(cc)
                db.session.flush()
                complaint.case_id = cc.id

            db.session.add(
                AIAnalysis(
                    complaint_id=complaint.id,
                    identified_problem=ai_res["identified_problem"],
                    normalized_title=ai_res["normalized_title"],
                    structured_description=ai_res["structured_description"],
                    suggested_category=ai_res["category"],
                    extracted_location=ai_res["extracted_location"],
                    recommended_department=ai_res["department"],
                    priority=ai_res["priority"],
                    recommendation_reason=ai_res["recommendation_reason"],
                    safety_indicators=json.dumps(ai_res["safety_indicators"]),
                    missing_information=json.dumps(ai_res["missing_information"]),
                    tool_trace=json.dumps(ai_res["tool_trace"]),
                    confidence=ai_res["confidence"],
                    analysis_provider=ai_res["analysis_provider"],
                    approved_by_citizen=True,
                    approved_by_admin=(s["status"] in ("Assigned", "In Progress", "Resolved")),
                )
            )

            db.session.add(
                ComplaintHistory(
                    complaint_id=complaint.id,
                    old_status=None,
                    new_status="Submitted",
                    remarks="[DEMO DATA] Initial citizen complaint submitted.",
                    updated_by=citizen.id,
                )
            )
            if s["status"] != "Submitted":
                db.session.add(
                    ComplaintHistory(
                        complaint_id=complaint.id,
                        old_status="Submitted",
                        new_status=s["status"],
                        remarks=f"[DEMO DATA] Status set to {s['status']} for hackathon walkthrough.",
                        updated_by=admin.id,
                    )
                )

            persist_related_links(complaint)

        db.session.add(
            Notification(
                user_id=citizen.id,
                title="Demo Data Loaded",
                message="Sample complaints have been seeded for exploring CivicSignal AI. Note: City Market reports CMP-2026-0001 and CMP-2026-0002 show duplicate detection.",
                level="info",
            )
        )
        db.session.add(
            ActivityLog(
                actor_id=admin.id,
                actor_name=admin.full_name,
                action="SEED_DEMO_DATA",
                target_type="System",
                target_id="init",
                details="Loaded 5 clearly labelled demo complaints across civic categories.",
            )
        )
        db.session.commit()
        print("[OK] Seeded 5 demo civic complaints (with duplicate detection demo pair).")
        print(f"     Demo Admin   : {admin_email} / (see DEMO_ADMIN_PASSWORD in .env)")
        print(f"     Demo Citizen : {citizen_email} / CitizenDemo@2026!")


if __name__ == "__main__":
    run_seed()
