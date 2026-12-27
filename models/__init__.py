"""
Model registry and shared civic domain constants.
"""
from models.user import User, utcnow
from models.department import Department
from models.civic_case import CivicCase
from models.complaint import (
    Complaint,
    AIAnalysis,
    RelatedComplaint,
    ComplaintHistory,
    Notification,
    ActivityLog,
)

ISSUE_CATEGORIES = [
    "Road Damage",
    "Garbage Collection",
    "Water Leakage",
    "Broken Streetlight",
    "Drainage & Sanitation",
    "Other",
]

PRIORITY_LEVELS = ["Low", "Medium", "High", "Critical"]

COMPLAINT_STATUSES = [
    "Submitted",
    "Under Review",
    "Approved",
    "Assigned",
    "In Progress",
    "Resolved",
    "Rejected",
]

CATEGORY_DEPARTMENT_MAP = {
    "Road Damage": "Road Maintenance Department",
    "Garbage Collection": "Municipal Sanitation Department",
    "Water Leakage": "Water Supply Department",
    "Broken Streetlight": "Electrical Maintenance Department",
    "Drainage & Sanitation": "Drainage Department",
    "Other": "Municipal Sanitation Department",
}

__all__ = [
    "User",
    "Department",
    "CivicCase",
    "Complaint",
    "AIAnalysis",
    "RelatedComplaint",
    "ComplaintHistory",
    "Notification",
    "ActivityLog",
    "ISSUE_CATEGORIES",
    "PRIORITY_LEVELS",
    "COMPLAINT_STATUSES",
    "CATEGORY_DEPARTMENT_MAP",
    "utcnow",
]
