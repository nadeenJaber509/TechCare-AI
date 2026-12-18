"""Deterministic support handoff intent; opening the form never writes a ticket."""
from __future__ import annotations

import re

OFFER_AR = "بقدر أفتحلك نموذج تذكرة دعم ليتابع معك فريق المتجر. بدك نكمل؟"
OFFER_EN = "I can open a support ticket form so the store team can follow up. Would you like to proceed?"

_EXPLICIT = re.compile(
    r"(?:بدي|بديش|اريد|أريد|عايز|ممكن|افتح|فتح|اعمل|إنشاء|انشاء)\s+(?:أفتح|افتح|فتح|أعمل|اعمل|إنشاء|انشاء|احكي|أحكي|أتواصل|اتواصل|موظف|حدا|شخص|دعم|تذكرة).*"
    r"(?:تذكرة|دعم|موظف|حدا|شخص|بشر|انسان)|"
    r"(?:تذكرة\s*دعم|دعم\s*بشري|موظف\s*دعم|support\s*ticket|human\s*support|"
    r"talk\s+to\s+(?:a\s+)?(?:human|person|agent)|speak\s+to\s+(?:a\s+)?(?:human|person|agent)|"
    r"create\s+(?:a\s+)?ticket|open\s+(?:a\s+)?ticket|"
    r"biddi\s+(?:a7ki|ahki|ehki)\s+ma3\s+(?:mowazaf|hada)|"
    r"biddi\s+(?:ticket|support)|bdi\s+(?:ticket|support))",
    re.I,
)
_UNRESOLVED = re.compile(
    r"(?:المشكلة\s+ما\s+انحلت|ما\s+انحلت|لسا\s+ما\s+(?:اشتغل|انحل)|"
    r"بدي\s+حدا\s+يتابع|مشكلتي\s+مستمرة|"
    r"still\s+(?:won.?t|doesn.?t|not)\s+(?:turn\s+on|work)|"
    r"(?:problem|issue)\s+(?:is\s+)?(?:not\s+resolved|unresolved)|"
    r"need\s+someone\s+to\s+help|didn.?t\s+(?:fix|solve|work))",
    re.I,
)
_YES = re.compile(r"^\s*(?:اه|آه|اها|ايوه|أيوه|نعم|تمام|يلا|ماشي|yes|yeah|ok|okay|sure|please|أكيد)\b", re.I)


def accepts_support_offer(question: str, history: list[dict]) -> bool:
    last = next((m.get("content", "") for m in reversed(history) if m.get("role") == "assistant"), "")
    return (OFFER_AR in last or OFFER_EN in last) and bool(_YES.search(question))


def support_intent(question: str, history: list[dict]) -> str | None:
    """Return open, offer, or None. Repair-only and policy requests stay elsewhere."""
    if accepts_support_offer(question, history):
        return "open"
    if re.search(r"بدي\s+حدا\s+يتابع\s+مشكلتي", question):
        return "open"
    if _EXPLICIT.search(question) and not re.search(r"بديش|don't|do not|no ticket", question, re.I):
        return "open"
    if _UNRESOLVED.search(question):
        return "offer"
    return None
