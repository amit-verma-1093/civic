"""
CivicCase model representing an approved municipal work case.
Multiple related citizen complaints may be linked to one CivicCase by an admin.
"""
from extensions import db
from models.user import utcnow


class CivicCase(db.Model):
    __tablename__ = "civic_cases"

    id = db.Column(db.Integer, primary_key=True)
    case_number = db.Column(db.String(40), unique=True, nullable=False, index=True)
    assigned_department = db.Column(db.String(120), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)
    priority = db.Column(db.String(20), nullable=False, default="Medium")
    status = db.Column(db.String(30), nullable=False, default="Approved", index=True)
    admin_notes = db.Column(db.Text, nullable=True)
    approved_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    department = db.relationship("Department", backref="cases")
    approver = db.relationship("User", foreign_keys=[approved_by])
    complaints = db.relationship("Complaint", backref="civic_case", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<CivicCase {self.case_number} [{self.status}]>"
