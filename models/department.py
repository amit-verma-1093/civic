"""
Department directory model (simulated internal municipal departments for MVP).
"""
import json
from extensions import db
from models.user import utcnow


class Department(db.Model):
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False, index=True)
    description = db.Column(db.String(300), nullable=True)
    supported_categories = db.Column(db.Text, nullable=False, default="[]")
    contact_email = db.Column(db.String(150), nullable=True)
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def get_supported_categories(self) -> list[str]:
        try:
            data = json.loads(self.supported_categories or "[]")
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, TypeError):
            return []

    def set_supported_categories(self, categories: list[str]) -> None:
        self.supported_categories = json.dumps(categories)

    def __repr__(self) -> str:
        return f"<Department {self.name}>"
