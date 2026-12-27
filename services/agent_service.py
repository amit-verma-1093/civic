"""
Agentic AI backend tools for CivicSignal AI.

All 7 required tools live here with explicit schemas and server-side validation.
The LLM may invoke read/analysis tools, while database-mutating case creation
always requires an authorized human/admin actor.
"""
from datetime import datetime, timezone
from extensions import db
from models import (
    ActivityLog,
    CivicCase,
    Complaint,
    ComplaintHistory,
    Department,
    ISSUE_CATEGORIES,
    Notification,
    User,
)
from services.department_service import recommend_department as _recommend_dept
from services.duplicate_service import find_similar_reports as _find_similar
from services.location_service import extract_location as _extract_loc
from services.priority_service import calculate_priority as _calc_priority


# Category keyword scoring table for deterministic classification
_CATEGORY_RULES = {
    "Road Damage": [
        "pothole", "road", "highway", "footpath", "pavement", "asphalt",
        "crack", "crater", "bump", "sinkhole", "deep hole", "tar", "surface damage",
    ],
    "Garbage Collection": [
        "garbage", "trash", "waste", "litter", "rubbish", "dump", "bin",
        "dustbin", "filth", "collection", "sweeping", "dead animal", "debris",
    ],
    "Water Leakage": [
        "water leak", "leakage", "leaking", "pipe burst", "broken pipe",
        "water supply", "tap", "contaminated water", "dirty water", "drinking water",
        "pipeline", "seepage",
    ],
    "Broken Streetlight": [
        "streetlight", "street light", "lamp post", "lamppost", "bulb",
        "no light", "dark street", "pole light", "flickering light", "power pole",
        "electrical",
    ],
    "Drainage & Sanitation": [
        "drain", "drainage", "sewer", "sewage", "manhole", "gutter", "culvert",
        "waterlog", "waterlogging", "clogged", "blocked drain", "overflow",
        "stagnant water", "toilet", "sanitation",
    ],
}


def classify_issue(description: str) -> dict:
    """
    Tool 1: Classify a citizen complaint description into an issue category
    and identify the core reported problem.
    """
    text = (description or "").strip()
    lower = text.lower()

    scores = {}
    matched_terms = {}
    for category, keywords in _CATEGORY_RULES.items():
        hits = [kw for kw in keywords if kw in lower]
        scores[category] = len(hits)
        matched_terms[category] = hits

    best_category = max(scores, key=lambda c: scores[c])
    best_score = scores[best_category]

    if best_score == 0:
        best_category = "Other"
        confidence = 0.45
        terms = []
    else:
        total_hits = sum(scores.values())
        ratio = best_score / max(1, total_hits)
        confidence = round(min(0.95, 0.58 + 0.12 * best_score + 0.18 * ratio), 2)
        terms = matched_terms[best_category]

    # Special refinement: rainwater inside pothole -> Road Damage (not Drainage)
    if "pothole" in lower and ("water" in lower or "rainwater" in lower):
        best_category = "Road Damage"
        confidence = max(confidence, 0.88)
        if "pothole" not in terms:
            terms.append("pothole")

    # Build a crisp identified problem phrase
    problem_phrases = {
        "Road Damage": (
            "Large pothole with water accumulation"
            if "pothole" in lower and ("rainwater" in lower or "water" in lower)
            else "Pothole / road surface damage"
            if "pothole" in lower or "hole" in lower
            else "Road or footpath damage"
        ),
        "Garbage Collection": "Uncollected garbage / waste accumulation",
        "Water Leakage": (
            "Water pipeline burst or major leakage"
            if "burst" in lower
            else "Water leakage / supply issue"
        ),
        "Broken Streetlight": "Non-functional or damaged streetlight",
        "Drainage & Sanitation": (
            "Open or damaged manhole / drainage hazard"
            if "manhole" in lower
            else "Blocked or overflowing drainage / sanitation issue"
        ),
        "Other": "General civic issue requiring manual review",
    }

    return {
        "category": best_category,
        "identified_problem": problem_phrases.get(best_category, "Civic infrastructure issue"),
        "matched_terms": terms[:5],
        "confidence": confidence,
    }


def extract_location(description: str) -> dict:
    """Tool 2: Extract approximate location hints from complaint text."""
    return _extract_loc(description)


def find_similar_reports(
    complaint_id: int | None = None,
    title: str = "",
    description: str = "",
    category: str = "",
    location_text: str = "",
    latitude: float | None = None,
    longitude: float | None = None,
) -> list[dict]:
    """Tool 3: Find potentially related existing complaints."""
    return _find_similar(
        complaint_id=complaint_id,
        title=title,
        description=description,
        category=category,
        location_text=location_text,
        latitude=latitude,
        longitude=longitude,
    )


def calculate_priority(complaint_data: dict) -> dict:
    """Tool 4: Calculate transparent priority recommendation and safety cues."""
    return _calc_priority(complaint_data or {})


def recommend_department(category: str) -> dict:
    """Tool 5: Recommend and validate the responsible municipal department."""
    return _recommend_dept(category)


def _next_case_number() -> str:
    year = datetime.now(timezone.utc).year
    count = CivicCase.query.count() + 1
    while CivicCase.query.filter_by(case_number=f"CASE-{year}-{count:04d}").first():
        count += 1
    return f"CASE-{year}-{count:04d}"


def create_civic_case(
    complaint_id: int,
    admin_user_id: int | None = None,
    department: str | None = None,
    priority: str | None = None,
    remarks: str | None = None,
) -> dict:
    """
    Tool 6: Create or attach an approved CivicCase for a complaint.
    SECURITY: Enforces that only an authenticated admin user can execute this write.
    """
    if not admin_user_id:
        return {
            "success": False,
            "error": "Human admin approval is required before creating an official civic case.",
        }

    admin = db.session.get(User, int(admin_user_id))
    if not admin or not admin.is_admin:
        return {
            "success": False,
            "error": "Unauthorized: only administrators may create civic cases.",
        }

    complaint = db.session.get(Complaint, int(complaint_id))
    if not complaint:
        return {"success": False, "error": "Complaint not found."}

    dept_name = (department or complaint.assigned_department or "").strip()
    if not dept_name:
        dept_name = _recommend_dept(complaint.category)["department"]
    dept_obj = Department.query.filter_by(name=dept_name).first()
    prio = (priority or complaint.priority or "Medium").strip()

    if complaint.civic_case:
        civic_case = complaint.civic_case
        civic_case.assigned_department = dept_name
        civic_case.department_id = dept_obj.id if dept_obj else None
        civic_case.priority = prio
        if remarks:
            civic_case.admin_notes = remarks
    else:
        civic_case = CivicCase(
            case_number=_next_case_number(),
            assigned_department=dept_name,
            department_id=dept_obj.id if dept_obj else None,
            priority=prio,
            status="Approved",
            admin_notes=remarks or "Approved via CivicSignal AI admin review workflow.",
            approved_by=admin.id,
        )
        db.session.add(civic_case)
        db.session.flush()
        complaint.case_id = civic_case.id

    old_status = complaint.status
    complaint.assigned_department = dept_name
    complaint.priority = prio
    complaint.status = "Assigned" if old_status in ("Submitted", "Under Review", "Approved") else old_status

    db.session.add(
        ComplaintHistory(
            complaint_id=complaint.id,
            old_status=old_status,
            new_status=complaint.status,
            remarks=remarks or f"Approved and routed to {dept_name} under {civic_case.case_number} (simulated assignment).",
            updated_by=admin.id,
        )
    )
    db.session.add(
        Notification(
            user_id=complaint.user_id,
            complaint_id=complaint.id,
            title=f"Complaint Approved ({complaint.complaint_code})",
            message=(
                f"Your complaint was approved under case {civic_case.case_number} "
                f"and assigned to {dept_name} (Priority: {prio})."
            ),
            level="success",
        )
    )
    db.session.add(
        ActivityLog(
            actor_id=admin.id,
            actor_name=admin.full_name,
            action="CREATE_CIVIC_CASE",
            target_type="CivicCase",
            target_id=civic_case.case_number,
            details=f"Linked {complaint.complaint_code} -> {dept_name} ({prio})",
        )
    )
    db.session.commit()

    return {
        "success": True,
        "case_id": civic_case.id,
        "case_number": civic_case.case_number,
        "assigned_department": civic_case.assigned_department,
        "priority": civic_case.priority,
        "status": complaint.status,
        "simulated_routing": True,
    }


def request_admin_approval(
    case_id: int | None = None,
    complaint_id: int | None = None,
    summary: str = "",
) -> dict:
    """
    Tool 7: Flag a complaint or case for human administrator review.
    Never auto-approves or auto-resolves issues.
    """
    if complaint_id is not None:
        complaint = db.session.get(Complaint, int(complaint_id))
        if complaint and complaint.status == "Submitted":
            old_status = complaint.status
            complaint.status = "Under Review"
            db.session.add(
                ComplaintHistory(
                    complaint_id=complaint.id,
                    old_status=old_status,
                    new_status="Under Review",
                    remarks=summary or "AI analysis submitted for human administrator review.",
                    updated_by=None,
                )
            )
            db.session.commit()

    return {
        "approval_requested": True,
        "requires_human_review": True,
        "case_id": case_id,
        "complaint_id": complaint_id,
        "message": (
            "Queued for administrator review. "
            "No official department routing or resolution occurs without admin approval."
        ),
    }


# ---------------------------------------------------------------------------
# Tool Metadata Schemas for OpenAI & Gemini Function Calling
# ---------------------------------------------------------------------------

OPENAI_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "classify_issue",
            "description": "Classify a citizen civic complaint description into a category and identify the core problem.",
            "parameters": {
                "type": "object",
                "properties": {
                    "description": {"type": "string", "description": "Raw complaint description from the citizen."}
                },
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "extract_location",
            "description": "Extract approximate landmarks or road mentions from the complaint text without inventing coordinates.",
            "parameters": {
                "type": "object",
                "properties": {
                    "description": {"type": "string", "description": "Complaint text to scan for location hints."}
                },
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_priority",
            "description": "Compute a transparent rule-based priority score and safety indicators for a civic complaint.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "category": {"type": "string", "enum": ISSUE_CATEGORIES},
                    "location_text": {"type": "string"},
                },
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recommend_department",
            "description": "Map and validate a civic issue category to the configured municipal department directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": ISSUE_CATEGORIES}
                },
                "required": ["category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_similar_reports",
            "description": "Search existing citizen complaints for potentially similar reports using text similarity and proximity.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "category": {"type": "string"},
                    "location_text": {"type": "string"},
                },
                "required": ["description"],
            },
        },
    },
]

GEMINI_TOOL_SCHEMAS = [
    {
        "functionDeclarations": [
            item["function"] for item in OPENAI_TOOL_SCHEMAS
        ]
    }
]


def execute_safe_agent_tool(tool_name: str, args: dict, context: dict | None = None):
    """
    Allow-listed tool executor called by the LLM tool-calling loop.
    Notice `create_civic_case` is intentionally NOT exposed to the citizen-facing LLM loop.
    """
    context = context or {}
    args = args or {}

    if tool_name == "classify_issue":
        return classify_issue(args.get("description") or context.get("description", ""))

    if tool_name == "extract_location":
        return extract_location(args.get("description") or context.get("description", ""))

    if tool_name == "calculate_priority":
        return calculate_priority(
            {
                "title": args.get("title") or context.get("title", ""),
                "description": args.get("description") or context.get("description", ""),
                "category": args.get("category") or context.get("category", "Other"),
                "location_text": args.get("location_text") or context.get("location_text", ""),
            }
        )

    if tool_name == "recommend_department":
        return recommend_department(args.get("category") or context.get("category", "Other"))

    if tool_name == "find_similar_reports":
        return find_similar_reports(
            complaint_id=context.get("complaint_id"),
            title=args.get("title") or context.get("title", ""),
            description=args.get("description") or context.get("description", ""),
            category=args.get("category") or context.get("category", ""),
            location_text=args.get("location_text") or context.get("location_text", ""),
            latitude=context.get("latitude"),
            longitude=context.get("longitude"),
        )

    return {"error": f"Tool '{tool_name}' is not permitted in this analysis context."}
