"""The plain-Python part of booking: form checks, summary text, and the battery safety rule.

The model only opens the form. It never writes to the database.
"""
from __future__ import annotations

import re
from datetime import timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from backend.models.operations import RepairRequestCreate
from backend.tools.booking import BookingResult, Slot

LOCAL = ZoneInfo("Asia/Hebron")
DEVICES = {"smartphone": ("تلفون", "Phone"), "laptop": ("لابتوب", "Laptop"),
           "tablet": ("تابلت", "Tablet"), "accessory": ("إكسسوار", "Accessory")}
DAYS_AR = ["الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]

_DIACRITICS = re.compile(r"[ً-ْ]")
_DANGER = re.compile(
    r"منفوخ|منتفخ|نافخ|انتفاخ|دخان|بدخن|شرر|ريحة (حرق|احتراق|شياط)|محروق|احترق|ولع|"
    r"سخن (كتير|جدا)|حرارة (عالية|شديدة)|وقع (بالمي|في الماء)|دخل (عليه )?مي|"
    r"swollen|swelling|smok|spark|burning|overheat|caught fire|water damage|liquid", re.I)

SAFETY_AR = ("⚠️ للسلامة: وقّف الشحن، وافصل الكهرباء إذا بتقدر بأمان. لا تثقب البطارية ولا تحركها "
             "بدون ضرورة، وأبعد الناس عن الجهاز. إذا في دخان أو نار اتصل بالطوارئ.\n\nالمصدر: TC-SAFE-03")
SAFETY_EN = ("⚠️ Safety: stop charging and disconnect from power only if it is safe. Do not puncture "
             "or move a swollen battery without need, and keep people away. For smoke or fire, call "
             "emergency services.\n\nSource: TC-SAFE-03")


OFFER_AR = "بدك أحجزلك موعد صيانة؟"
OFFER_EN = "Do you want me to book a repair?"

_ASKS = re.compile(r"صلح|صليح|صيان|حجز|موعد|\b(repair|fix|book|booking|appointment)\b", re.I)
_YES = re.compile(r"^\s*(اه|آه|اها|ايوه|أيوه|ايوا|نعم|اوك|أوك|تمام|يلا|ماشي|yes|yeah|ok|okay|sure)\b", re.I)


def accepts_offer(question: str, history: list[dict]) -> bool:
    """A short "yes" right after the assistant offered a booking."""
    last = next((m["content"] for m in reversed(history) if m["role"] == "assistant"), "")
    return (OFFER_AR in last or OFFER_EN in last) and bool(_YES.search(question))


def asks_for_booking(question: str, history: list[dict]) -> bool:
    """The form opens only when the customer asks. A described problem is not a request."""
    return bool(_ASKS.search(_DIACRITICS.sub("", question))) or accepts_offer(question, history)


def safety_warning(text: str, arabic: bool) -> str | None:
    """A fixed warning for dangerous symptoms. It does not depend on the model."""
    if not _DANGER.search(_DIACRITICS.sub("", text)):
        return None
    return SAFETY_AR if arabic else SAFETY_EN


class BookingDraft(BaseModel):
    name: str = ""
    phone: str = ""
    category: str = "smartphone"
    device: str = ""
    problem: str = ""
    slot_id: int = 0


def check_draft(draft: BookingDraft, arabic: bool) -> list[str]:
    """What is still missing or wrong, in the customer's language."""
    errors = []
    if not 2 <= len(draft.name.strip()) <= 60:
        errors.append(("اكتب اسمك.", "Write your name."))
    if not re.fullmatch(r"\+?\d{8,15}", draft.phone.strip().replace(" ", "").replace("-", "")):
        errors.append(("اكتب رقم من 8 إلى 15 خانة.", "Write a number of 8 to 15 digits."))
    if not 2 <= len(draft.device.strip()) <= 100:
        errors.append(("اكتب ماركة الجهاز وموديله.", "Write the device brand and model."))
    if not 3 <= len(draft.problem.strip()) <= 500:
        errors.append(("اكتب المشكلة.", "Describe the problem."))
    if draft.slot_id <= 0:
        errors.append(("اختر موعد.", "Choose a time."))
    return [ar if arabic else en for ar, en in errors]


def build_request(draft: BookingDraft, session_id: UUID, service_id: int, key: str) -> RepairRequestCreate:
    category = DEVICES[draft.category][1]
    return RepairRequestCreate(
        session_id=session_id, service_id=service_id, slot_id=draft.slot_id,
        device_description=f"{category}: {draft.device.strip()}",
        issue_summary=draft.problem.strip(),
        contact_reference=f"{draft.name.strip()} | {draft.phone.strip()}",
        idempotency_key=key,
    )


def slot_label(slot: Slot, arabic: bool) -> str:
    local = slot.starts_at.replace(tzinfo=timezone.utc).astimezone(LOCAL)
    day = DAYS_AR[local.weekday()] if arabic else f"{local:%a}"
    return f"{day} {local:%d/%m} - {local:%H:%M}"


def summary_text(draft: BookingDraft, when: str, arabic: bool) -> str:
    device = DEVICES[draft.category][0 if arabic else 1]
    labels = (["الاسم", "الرقم", "الجهاز", "المشكلة", "الموعد"] if arabic
              else ["Name", "Phone", "Device", "Problem", "Time"])
    values = [draft.name, draft.phone, f"{device} - {draft.device}", draft.problem, when]
    head = "راجع الحجز قبل التأكيد:" if arabic else "Check the booking before you confirm:"
    # The values are customer text, so Markdown characters are escaped.
    safe = [re.sub(r"([\\`*_\[\]<>#$~|])", r"\\\1", " ".join(v.split())) for v in values]
    return head + "\n\n" + "\n".join(f"- **{label}:** {value}" for label, value in zip(labels, safe))


def result_text(result: BookingResult, when: str, arabic: bool) -> str:
    if result.ok:
        return (f"تم الحجز. رقم الحجز: **{result.reference}**\n\nالموعد: {when}" if arabic
                else f"Booked. Your reference: **{result.reference}**\n\nTime: {when}")
    if result.error == "slot_unavailable":
        return ("هاد الموعد ما عاد متاح. اختر موعد ثاني." if arabic
                else "This time is no longer available. Choose another one.")
    return ("ما انحفظ الحجز. جرب مرة ثانية." if arabic else "The booking was not saved. Please try again.")
