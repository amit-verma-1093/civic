"""
Compatibility shim forwarding AI analysis calls to `services/gemini_service.py`.
"""
from services.gemini_service import analyze_complaint, get_ai_status

__all__ = ["analyze_complaint", "get_ai_status"]
