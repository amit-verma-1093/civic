"""
Department directory service.
Validates AI recommendations against configured SQLite departments.
Note: Internal department routing is simulated for the hackathon MVP.
"""
from models import CATEGORY_DEPARTMENT_MAP, Department


def get_active_departments() -> list[Department]:
    """Return all active departments ordered by name."""
    try:
        return (
            Department.query.filter_by(active=True)
            .order_by(Department.name.asc())
            .all()
        )
    except Exception:
        return []


def recommend_department(category: str) -> dict:
    """
    Recommend a department for a civic issue category and validate it
    against the configured department directory.
    """
    clean_category = (category or "Other").strip()
    departments = get_active_departments()

    # Prefer DB-configured department that supports the requested category
    for dept in departments:
        if clean_category in dept.get_supported_categories():
            return {
                "category": clean_category,
                "department": dept.name,
                "department_id": dept.id,
                "validated": True,
                "simulated": True,
                "source": "department_directory",
            }

    # Safe fallback to default mapping
    mapped_name = CATEGORY_DEPARTMENT_MAP.get(
        clean_category, "Municipal Sanitation Department"
    )
    for dept in departments:
        if dept.name == mapped_name:
            return {
                "category": clean_category,
                "department": dept.name,
                "department_id": dept.id,
                "validated": True,
                "simulated": True,
                "source": "default_category_map",
            }

    return {
        "category": clean_category,
        "department": mapped_name,
        "department_id": None,
        "validated": False,
        "simulated": True,
        "source": "static_fallback_map",
    }


def validate_department_name(name: str) -> tuple[bool, str]:
    """Ensure a department name belongs to the active directory."""
    if not name:
        return False, "Department name is required."
    dept = Department.query.filter_by(name=name.strip(), active=True).first()
    if dept:
        return True, dept.name
    return False, "Selected department is not in the active department directory."
