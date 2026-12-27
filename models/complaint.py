"""
Core complaint, AI analysis, duplicate link, history, notification, and activity log models.
"""
import json
from extensions import db
from models.user import utcnow


class Complaint(db.Model):
    __tablename__ = "complaints"

    id = db.Column(db.Integer, primary_key=True)
    complaint_code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    case_id = db.Column(db.Integer, db.ForeignKey("civic_cases.id"), nullable=True)

    title = db.Column(db.String(180), nullable=False)
    original_description = db.Column(db.Text, nullable=False)
    structured_description = db.Column(db.Text, nullable=True)
    category = db.Column(db.String(60), nullable=False, index=True)
    image_path = db.Column(db.String(255), nullable=True)

    location_text = db.Column(db.String(255), nullable=False)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)

    priority = db.Column(db.String(20), nullable=False, default="Medium", index=True)
    status = db.Column(db.String(30), nullable=False, default="Submitted", index=True)
    assigned_department = db.Column(db.String(120), nullable=True)
    rejection_reason = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    # Relationships
    analyses = db.relationship(
        "AIAnalysis",
        backref="complaint",
        lazy="dynamic",
        cascade="all, delete-orphan",
        order_by="AIAnalysis.created_at.desc()",
    )
    history_entries = db.relationship(
        "ComplaintHistory",
        backref="complaint",
        lazy="dynamic",
        cascade="all, delete-orphan",
        order_by="ComplaintHistory.created_at.desc()",
    )
    related_links = db.relationship(
        "RelatedComplaint",
        foreign_keys="RelatedComplaint.complaint_id",
        backref="source_complaint",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    @property
    def latest_analysis(self):
        return self.analyses.first()

    @property
    def has_coordinates(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    def to_map_dict(self) -> dict:
        """Safe summary dict for Leaflet map markers (no private citizen contact info)."""
        return {
            "id": self.id,
            "code": self.complaint_code,
            "title": self.title,
            "category": self.category,
            "priority": self.priority,
            "status": self.status,
            "location": self.location_text,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "department": self.assigned_department or "Pending Assignment",
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M"),
        }

    def __repr__(self) -> str:
        return f"<Complaint {self.complaint_code} [{self.status}]>"


class AIAnalysis(db.Model):
    __tablename__ = "ai_analyses"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(
        db.Integer, db.ForeignKey("complaints.id"), nullable=False, index=True
    )

    identified_problem = db.Column(db.String(255), nullable=False)
    normalized_title = db.Column(db.String(180), nullable=False)
    structured_description = db.Column(db.Text, nullable=False)
    suggested_category = db.Column(db.String(60), nullable=True)
    extracted_location = db.Column(db.String(255), nullable=True)
    recommended_department = db.Column(db.String(120), nullable=False)
    priority = db.Column(db.String(20), nullable=False)
    recommendation_reason = db.Column(db.Text, nullable=False)
    safety_indicators = db.Column(db.Text, nullable=False, default="[]")
    missing_information = db.Column(db.Text, nullable=False, default="[]")
    tool_trace = db.Column(db.Text, nullable=False, default="[]")
    confidence = db.Column(db.Float, nullable=False, default=0.75)
    analysis_provider = db.Column(db.String(80), nullable=False, default="rule-based-fallback")
    approved_by_citizen = db.Column(db.Boolean, default=False, nullable=False)
    approved_by_admin = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def _parse_list(self, value: str) -> list:
        try:
            parsed = json.loads(value or "[]")
            return parsed if isinstance(parsed, list) else []
        except (json.JSONDecodeError, TypeError):
            return []

    def get_safety_indicators(self) -> list[str]:
        return self._parse_list(self.safety_indicators)

    def get_missing_information(self) -> list[str]:
        return self._parse_list(self.missing_information)

    def get_tool_trace(self) -> list[dict]:
        return self._parse_list(self.tool_trace)


class RelatedComplaint(db.Model):
    __tablename__ = "related_complaints"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(
        db.Integer, db.ForeignKey("complaints.id"), nullable=False, index=True
    )
    related_complaint_id = db.Column(
        db.Integer, db.ForeignKey("complaints.id"), nullable=False, index=True
    )
    similarity_score = db.Column(db.Float, nullable=False)
    distance_meters = db.Column(db.Float, nullable=True)
    reviewed_by_admin = db.Column(db.Boolean, default=False, nullable=False)
    admin_decision = db.Column(db.String(30), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    related_complaint = db.relationship(
        "Complaint", foreign_keys=[related_complaint_id]
    )


class ComplaintHistory(db.Model):
    __tablename__ = "complaint_history"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(
        db.Integer, db.ForeignKey("complaints.id"), nullable=False, index=True
    )
    old_status = db.Column(db.String(30), nullable=True)
    new_status = db.Column(db.String(30), nullable=False)
    remarks = db.Column(db.Text, nullable=True)
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    actor = db.relationship("User", foreign_keys=[updated_by])


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=True)
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False)
    level = db.Column(db.String(20), nullable=False, default="info")
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    complaint = db.relationship("Complaint", foreign_keys=[complaint_id])


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    actor_name = db.Column(db.String(120), nullable=False, default="System")
    action = db.Column(db.String(100), nullable=False, index=True)
    target_type = db.Column(db.String(50), nullable=True)
    target_id = db.Column(db.String(60), nullable=True)
    details = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    actor = db.relationship("User", foreign_keys=[actor_id])
