"""
Google Gemini AI service for CivicSignal AI using the official `google-genai` SDK.

Features:
- Real Gemini function/tool calling via modular backend tools in `services/agent_service.py`
- Structured JSON output validation (strict schema, safe defaults)
- Honest, clearly labelled rule-based fallback when GEMINI_API_KEY is missing/placeholder
  or when the Gemini API cannot be reached.
- Never prints or exposes API keys to logs or frontend code.
"""
import json
import re
from flask import current_app
from models import ISSUE_CATEGORIES, PRIORITY_LEVELS
from services.agent_service import (
    calculate_priority,
    classify_issue,
    execute_safe_agent_tool,
    extract_location,
    find_similar_reports,
    recommend_department,
)

# Import official Google Gen AI SDK safely so fallback still works if not yet installed
try:
    from google import genai
    from google.genai import types as genai_types

    HAS_GOOGLE_GENAI = True
except Exception:
    genai = None
    genai_types = None
    HAS_GOOGLE_GENAI = False


SYSTEM_INSTRUCTION = """You are CivicSignal AI, a careful civic complaint analysis agent.
Convert unstructured citizen complaints into clear, structured JSON for human review.

Mandatory rules:
1. Call the provided backend tools (`classify_issue`, `extract_location`, `calculate_priority`,
   `recommend_department`, `find_similar_reports`) to ground your analysis in backend rules and records.
2. NEVER invent exact street numbers, addresses, or GPS coordinates.
3. NEVER claim an issue is "verified" or "confirmed". Distinguish citizen-reported facts from AI inferences.
4. Clearly list missing information that would help municipal staff locate or inspect the issue.
5. Return ONLY a valid JSON object with these exact keys:
{
  "identified_problem": "...",
  "category": "one of: Road Damage, Garbage Collection, Water Leakage, Broken Streetlight, Drainage & Sanitation, Other",
  "normalized_title": "...",
  "structured_description": "...",
  "extracted_location": "string or null",
  "priority": "one of: Low, Medium, High, Critical",
  "department": "...",
  "safety_indicators": ["..."],
  "recommendation_reason": "...",
  "missing_information": ["..."],
  "confidence": 0.0
}
"""


def get_ai_status() -> dict:
    """Return safe, key-free status info for UI banners and diagnostics."""
    has_key = bool(current_app.config.get("GEMINI_API_KEY"))
    model = current_app.config.get("GEMINI_MODEL", "gemini-2.5-flash")
    if has_key and HAS_GOOGLE_GENAI:
        return {
            "configured": True,
            "sdk_installed": True,
            "provider": f"Gemini API ({model})",
            "mode": "gemini",
            "message": f"Connected configuration ready using Google Gemini ({model}).",
        }
    if has_key and not HAS_GOOGLE_GENAI:
        return {
            "configured": False,
            "sdk_installed": False,
            "provider": "Rule-Based Fallback (google-genai SDK missing)",
            "mode": "fallback",
            "message": "GEMINI_API_KEY is set, but `google-genai` is not installed in venv. Using local fallback.",
        }
    return {
        "configured": False,
        "sdk_installed": HAS_GOOGLE_GENAI,
        "provider": "Rule-Based Development Fallback",
        "mode": "fallback",
        "message": (
            "GEMINI_API_KEY is not configured yet in .env. "
            "Running clearly labelled local rule-based tools until you add your Gemini API key."
        ),
    }


def _safe_parse_json(text: str) -> dict | None:
    """Extract and parse a JSON object from Gemini text output."""
    if not text:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group(0))
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def _build_missing_info(description: str, loc_result: dict, has_coords: bool, has_photo: bool) -> list[str]:
    missing = []
    if loc_result.get("missing_exact_location") and not has_coords:
        missing.append("Exact road name, landmark, or map pin")
    if len((description or "").split()) < 10:
        missing.append("Additional details describing severity or extent")
    if not has_photo:
        missing.append("Optional photo evidence for visual verification")
    time_words = ("since", "day", "week", "hour", "today", "yesterday", "morning", "night", "month")
    if not any(word in (description or "").lower() for word in time_words):
        missing.append("How long the issue has been present")
    return missing


def _normalize_output(raw: dict, fallback_data: dict, provider_label: str, tool_trace: list, similar_reports: list, is_fallback: bool) -> dict:
    """Validate and enforce strict JSON structure & backend department mapping."""
    category = raw.get("category") if raw.get("category") in ISSUE_CATEGORIES else fallback_data["category"]
    priority = raw.get("priority") if raw.get("priority") in PRIORITY_LEVELS else fallback_data["priority"]

    # Always validate department against the SQLite department directory
    dept_info = recommend_department(category)
    department = dept_info["department"]

    try:
        confidence = round(max(0.1, min(0.99, float(raw.get("confidence", fallback_data["confidence"])))), 2)
    except (TypeError, ValueError):
        confidence = fallback_data["confidence"]

    safety = raw.get("safety_indicators")
    if not isinstance(safety, list) or not safety:
        safety = fallback_data["safety_indicators"]

    missing = raw.get("missing_information")
    if not isinstance(missing, list):
        missing = fallback_data["missing_information"]

    return {
        "identified_problem": str(raw.get("identified_problem") or fallback_data["identified_problem"])[:250],
        "category": category,
        "normalized_title": str(raw.get("normalized_title") or fallback_data["normalized_title"])[:175],
        "structured_description": str(raw.get("structured_description") or fallback_data["structured_description"])[:1200],
        "extracted_location": raw.get("extracted_location") or fallback_data["extracted_location"],
        "priority": priority,
        "department": department,
        "safety_indicators": [str(item)[:100] for item in safety[:6]],
        "recommendation_reason": str(raw.get("recommendation_reason") or fallback_data["recommendation_reason"])[:500],
        "missing_information": [str(item)[:140] for item in missing[:5]],
        "confidence": confidence,
        "analysis_provider": provider_label,
        "is_fallback": is_fallback,
        "requires_human_review": True,
        "disclaimer": (
            "AI output is a recommendation based solely on citizen-reported text. "
            "It is not field-verified and requires administrator approval before routing."
        ),
        "similar_reports": similar_reports,
        "tool_trace": tool_trace,
    }


def _run_rule_based_agent(context: dict) -> tuple[dict, list, list]:
    """
    Transparent local fallback executing the exact same 5 safe backend tools.
    Clearly labelled in UI and database as `rule-based-fallback`.
    """
    description = (context.get("description") or "").strip()
    title = (context.get("title") or "").strip()
    location_text = (context.get("location_text") or "").strip()
    latitude = context.get("latitude")
    longitude = context.get("longitude")
    has_coords = latitude is not None and longitude is not None
    has_photo = bool(context.get("has_photo", False))

    tool_trace = []

    cls_res = classify_issue(f"{title} {description}")
    tool_trace.append({
        "step": 1,
        "tool": "classify_issue",
        "input": {"description_preview": (description[:100] + "...") if len(description) > 100 else description},
        "output": cls_res,
    })

    category = cls_res["category"]
    user_category = (context.get("category") or "").strip()
    if category == "Other" and user_category in ISSUE_CATEGORIES and user_category != "Other":
        category = user_category

    loc_res = extract_location(description)
    tool_trace.append({
        "step": 2,
        "tool": "extract_location",
        "input": {"source": "complaint_description"},
        "output": loc_res,
    })
    extracted_loc = loc_res.get("extracted_location") or (location_text or None)

    prio_res = calculate_priority({
        "title": title,
        "description": description,
        "category": category,
        "location_text": location_text or (extracted_loc or ""),
    })
    tool_trace.append({
        "step": 3,
        "tool": "calculate_priority",
        "input": {"category": category, "has_location_text": bool(location_text or extracted_loc)},
        "output": prio_res,
    })

    dept_res = recommend_department(category)
    tool_trace.append({
        "step": 4,
        "tool": "recommend_department",
        "input": {"category": category},
        "output": dept_res,
    })

    similar = find_similar_reports(
        complaint_id=context.get("complaint_id"),
        title=title,
        description=description,
        category=category,
        location_text=location_text or (extracted_loc or ""),
        latitude=latitude,
        longitude=longitude,
    )
    tool_trace.append({
        "step": 5,
        "tool": "find_similar_reports",
        "input": {"category": category, "has_coordinates": has_coords},
        "output": {"matches_found": len(similar), "match_codes": [m["complaint_code"] for m in similar]},
    })

    loc_suffix = f" near {loc_res['extracted_location']}" if loc_res.get("extracted_location") else ""
    normalized_title = title if title and len(title) >= 6 else f"{cls_res['identified_problem']}{loc_suffix}"[:120]

    loc_clause = (
        f"near {loc_res['extracted_location']}"
        if loc_res.get("extracted_location")
        else f"at the reported location ({location_text})"
        if location_text
        else "at an unspecified location"
    )
    structured_description = (
        f"Reported Issue: {cls_res['identified_problem']} has been reported {loc_clause}. "
        f"Citizen Report Summary: \"{description[:400].strip()}\" "
        f"Automated Recommendation (Unverified): Priority {prio_res['priority']}, "
        f"Department {dept_res['department']}."
    )

    result = {
        "identified_problem": cls_res["identified_problem"],
        "category": category,
        "normalized_title": normalized_title,
        "structured_description": structured_description,
        "extracted_location": extracted_loc,
        "priority": prio_res["priority"],
        "department": dept_res["department"],
        "safety_indicators": prio_res["safety_indicators"],
        "recommendation_reason": prio_res["recommendation_reason"],
        "missing_information": _build_missing_info(description, loc_res, has_coords, has_photo),
        "confidence": cls_res["confidence"],
    }
    return result, tool_trace, similar


def _build_gemini_tool_declarations():
    """Build official google-genai FunctionDeclaration objects."""
    return [
        genai_types.Tool(
            function_declarations=[
                genai_types.FunctionDeclaration(
                    name="classify_issue",
                    description="Classify a citizen civic complaint description into an issue category and identify the core problem.",
                    parameters={
                        "type": "OBJECT",
                        "properties": {
                            "description": {"type": "STRING", "description": "Raw complaint text from the citizen."}
                        },
                        "required": ["description"],
                    },
                ),
                genai_types.FunctionDeclaration(
                    name="extract_location",
                    description="Extract approximate landmark or road mentions from text without inventing exact GPS coordinates.",
                    parameters={
                        "type": "OBJECT",
                        "properties": {
                            "description": {"type": "STRING", "description": "Complaint text to scan for location hints."}
                        },
                        "required": ["description"],
                    },
                ),
                genai_types.FunctionDeclaration(
                    name="calculate_priority",
                    description="Compute a transparent priority level and safety indicators using backend rules.",
                    parameters={
                        "type": "OBJECT",
                        "properties": {
                            "title": {"type": "STRING"},
                            "description": {"type": "STRING"},
                            "category": {"type": "STRING"},
                            "location_text": {"type": "STRING"},
                        },
                        "required": ["description"],
                    },
                ),
                genai_types.FunctionDeclaration(
                    name="recommend_department",
                    description="Map and validate a civic issue category against the active municipal department directory.",
                    parameters={
                        "type": "OBJECT",
                        "properties": {
                            "category": {"type": "STRING", "description": "One of the configured civic issue categories."}
                        },
                        "required": ["category"],
                    },
                ),
                genai_types.FunctionDeclaration(
                    name="find_similar_reports",
                    description="Search existing citizen complaints for potentially similar reports using text similarity and proximity.",
                    parameters={
                        "type": "OBJECT",
                        "properties": {
                            "title": {"type": "STRING"},
                            "description": {"type": "STRING"},
                            "category": {"type": "STRING"},
                            "location_text": {"type": "STRING"},
                        },
                        "required": ["description"],
                    },
                ),
            ]
        )
    ]


def _run_gemini_tool_agent(context: dict, api_key: str, model_name: str) -> tuple[dict | None, list, list]:
    """
    Execute a multi-step Gemini agentic loop using the official `google-genai` SDK.
    No API keys are logged, and only safe read/analysis tools are exposed.
    """
    client = genai.Client(api_key=api_key)
    tools = _build_gemini_tool_declarations()

    user_prompt = (
        f"Analyze the following citizen civic complaint using the available tools, "
        f"then respond with ONLY valid JSON:\n"
        f"- Title: {context.get('title', '')}\n"
        f"- Citizen-selected category: {context.get('category', '')}\n"
        f"- Manual location: {context.get('location_text', '')}\n"
        f"- Has map/GPS coordinates: {context.get('latitude') is not None}\n"
        f"- Has photo attached: {bool(context.get('has_photo', False))}\n"
        f"- Description: {context.get('description', '')}"
    )

    contents = [
        genai_types.Content(
            role="user",
            parts=[genai_types.Part.from_text(text=user_prompt)],
        )
    ]
    config = genai_types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        tools=tools,
        temperature=0.2,
    )

    tool_trace = []
    similar_reports = []

    for _ in range(5):
        response = client.models.generate_content(
            model=model_name,
            contents=contents,
            config=config,
        )

        # Capture model turn
        if not response.candidates:
            break
        model_content = response.candidates[0].content
        contents.append(model_content)

        # Check for function calls emitted by Gemini
        fn_calls = response.function_calls or []
        if not fn_calls:
            parsed = _safe_parse_json(response.text or "")
            return parsed, tool_trace, similar_reports

        # Execute each requested backend tool safely and send results back to Gemini
        response_parts = []
        for fc in fn_calls:
            fn_name = fc.name
            fn_args = dict(fc.args) if fc.args else {}
            tool_output = execute_safe_agent_tool(fn_name, fn_args, context)

            if fn_name == "find_similar_reports" and isinstance(tool_output, list):
                similar_reports = tool_output

            tool_trace.append({
                "step": len(tool_trace) + 1,
                "tool": fn_name,
                "input": fn_args,
                "output": (
                    {"matches_found": len(tool_output), "match_codes": [m["complaint_code"] for m in tool_output]}
                    if fn_name == "find_similar_reports" and isinstance(tool_output, list)
                    else tool_output
                ),
            })

            response_parts.append(
                genai_types.Part.from_function_response(
                    name=fn_name,
                    response={"result": tool_output},
                )
            )

        contents.append(genai_types.Content(role="user", parts=response_parts))

    return None, tool_trace, similar_reports


def analyze_complaint(context: dict) -> dict:
    """
    Main entry point for complaint analysis.
    Uses Google Gemini (`google-genai`) with real function calling when GEMINI_API_KEY
    is configured; otherwise runs the clearly labelled rule-based fallback.
    """
    fallback_raw, fallback_trace, fallback_similar = _run_rule_based_agent(context)

    api_key = current_app.config.get("GEMINI_API_KEY", "")
    model_name = current_app.config.get("GEMINI_MODEL", "gemini-2.5-flash")

    if api_key and HAS_GOOGLE_GENAI:
        try:
            parsed, gem_trace, gem_similar = _run_gemini_tool_agent(context, api_key, model_name)
            if parsed:
                return _normalize_output(
                    parsed,
                    fallback_raw,
                    f"gemini:{model_name} (google-genai tool-calling)",
                    gem_trace or fallback_trace,
                    gem_similar if gem_trace else fallback_similar,
                    is_fallback=False,
                )
            result = _normalize_output(
                fallback_raw,
                fallback_raw,
                "rule-based-fallback (invalid Gemini JSON)",
                gem_trace or fallback_trace,
                gem_similar or fallback_similar,
                is_fallback=True,
            )
            result["fallback_reason"] = (
                "Gemini did not return valid structured JSON. "
                "Local rule-based analysis was used instead."
            )
            return result
        except Exception as exc:
            # Never log the API key; log only the safe exception type/message
            current_app.logger.warning("Gemini API call failed; using fallback (%s).", type(exc).__name__)
            result = _normalize_output(
                fallback_raw,
                fallback_raw,
                "rule-based-fallback (Gemini unavailable)",
                fallback_trace,
                fallback_similar,
                is_fallback=True,
            )
            result["fallback_reason"] = (
                "Could not connect to the Gemini API (verify GEMINI_API_KEY and GEMINI_MODEL in .env). "
                "Clearly labelled rule-based fallback tools were executed instead."
            )
            return result

    reason = (
        "GEMINI_API_KEY is not set in .env yet."
        if not api_key
        else "Official google-genai SDK is not installed in venv."
    )
    result = _normalize_output(
        fallback_raw,
        fallback_raw,
        "rule-based-fallback (no Gemini API key)",
        fallback_trace,
        fallback_similar,
        is_fallback=True,
    )
    result["fallback_reason"] = (
        f"{reason} Executed local agentic Python tools "
        "(classify_issue, extract_location, calculate_priority, recommend_department, find_similar_reports). "
        "This is NOT a real Gemini API response."
    )
    return result
