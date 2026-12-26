
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Optional, Literal

from pydantic import BaseModel, Field

from backend.app.ai.llm import llm
from backend.app.ai.state import ConversationState


# ---------------------------------------------------------
# 1. Structured extraction schema
# ---------------------------------------------------------


from typing import Literal
from pydantic import BaseModel, Field, field_validator


class ExtractedDetails(BaseModel):
    reattempt_date: str | None = None
    reattempt_slot: Literal["morning", "afternoon", "evening"] | None = None

    address_line1: str | None = None
    landmark: str | None = None
    city: str | None = None
    pincode: str | None = Field(default=None, pattern=r"^\d{6}$")

    payment_mode: Literal["prepaid"] | None = None
    rto_reason: str | None = None

    missing_fields: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str | None = None

    @field_validator(
        "reattempt_date",
        "reattempt_slot",
        "address_line1",
        "landmark",
        "city",
        "pincode",
        "payment_mode",
        "rto_reason",
        "clarification_question",
        mode="before",
    )
    @classmethod
    def normalize_empty_strings(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value
extraction_llm = llm.with_structured_output(
    ExtractedDetails,
    method="json_mode"
)
# ---------------------------------------------------------
# 2. Required fields by intent
# ---------------------------------------------------------

REQUIRED_FIELDS = {
    "reattempt": [
        "reattempt_date",
        "reattempt_slot",
    ],
    "address_update": [
        "address_line1",
        "city",
        "pincode",
    ],
    "prepaid": [
        "payment_mode",
    ],
    "rto_request": [],
}


FIELD_LABELS = {
    "reattempt_date": "delivery date",
    "reattempt_slot": "delivery time slot",
    "address_line1": "complete delivery address",
    "city": "city",
    "pincode": "six-digit pincode",
    "payment_mode": "payment preference",
}


# ---------------------------------------------------------
# 3. Date utilities
# ---------------------------------------------------------

def get_current_date() -> str:
    """Get today's date in Indian Standard Time."""

    return datetime.now(
        ZoneInfo("Asia/Kolkata")
    ).date().isoformat()


def calculate_relative_date(
    reference_date: str,
    offset_days: int,
) -> str:
    """Calculate a date relative to the reference date."""

    current = datetime.strptime(
        reference_date,
        "%Y-%m-%d",
    ).date()

    return (
        current + timedelta(days=offset_days)
    ).isoformat()


def extract_weekday_date(
    message: str,
    reference_date: str,
) -> str | None:
    """Resolve an English weekday reference to its next occurrence.

    If the named weekday is today, choose the next week's occurrence.
    This avoids proposing a past or same-day date when the customer says
    a weekday without specifying a date.
    """

    weekdays = {
        "monday": 0,
        "tuesday": 1,
        "wednesday": 2,
        "thursday": 3,
        "friday": 4,
        "saturday": 5,
        "sunday": 6,
    }

    normalized = message.casefold()
    current = datetime.strptime(
        reference_date,
        "%Y-%m-%d",
    ).date()

    for name, target_weekday in weekdays.items():
        if re.search(rf"\b{name}\b", normalized):
            days_ahead = (target_weekday - current.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7

            return (current + timedelta(days=days_ahead)).isoformat()

    return None


# ---------------------------------------------------------
# 4. Conversation history
# ---------------------------------------------------------

def format_conversation_history(
    messages: list[dict],
    limit: int = 6,
) -> str:
    """Format recent conversation messages."""

    if not messages:
        return "No previous conversation."

    formatted = []

    for item in messages[-limit:]:
        if not isinstance(item, dict):
            continue

        role = str(item.get("role", "unknown"))
        content = str(item.get("content", "")).strip()

        if content:
            formatted.append(
                f"{role}: {content[:1000]}"
            )

    if not formatted:
        return "No previous conversation."

    return "\n".join(formatted)


# ---------------------------------------------------------
# 5. Deterministic short-reply extraction
# ---------------------------------------------------------

SLOT_ALIASES = {
    "morning": "morning",
    "in the morning": "morning",
    "afternoon": "afternoon",
    "in the afternoon": "afternoon",
    "evening": "evening",
    "in the evening": "evening",

    "subah": "morning",
    "dopahar": "afternoon",
    "shaam": "evening",

    "सुबह": "morning",
    "दोपहर": "afternoon",
    "शाम": "evening",

    "காலை": "morning",
    "மதியம்": "afternoon",
    "மாலை": "evening",
}


def extract_simple_slot(message: str) -> Optional[str]:
    """Recognize an exact short delivery-slot reply."""

    normalized = " ".join(message.casefold().split())

    return SLOT_ALIASES.get(normalized)


# ---------------------------------------------------------
# 6. Fallback when LLM extraction fails
# ---------------------------------------------------------

def build_fallback_result(
    state: ConversationState,
    intent: str,
) -> dict:
    """
    Preserve previously extracted details when the LLM
    or structured-output parser fails.
    """

    fields = [
        "reattempt_date",
        "reattempt_slot",
        "address_line1",
        "landmark",
        "city",
        "pincode",
        "payment_mode",
        "rto_reason",
    ]

    data = {
        field: state.get(field)
        for field in fields
    }

    message = state.get(
        "latest_message",
        "",
    ).strip()

    # Recognize short delivery-slot replies.
    if intent == "reattempt":
        slot = extract_simple_slot(message)

        if slot:
            data["reattempt_slot"] = slot

    # Calculate missing required fields.
    missing = [
        field
        for field in REQUIRED_FIELDS.get(intent, [])
        if not data.get(field)
    ]

    data["missing_fields"] = missing
    data["needs_clarification"] = bool(missing)

    if missing:
        field = missing[0]
        label = FIELD_LABELS.get(field, field)

        data["clarification_question"] = (
            f"Could you please provide your {label}?"
        )
    else:
        data["clarification_question"] = None

    return data


# ---------------------------------------------------------
# 7. Main extraction function
# ---------------------------------------------------------

def extract_customer_details(
    state: ConversationState,
) -> dict:
    """
    Extract customer information for delivery actions.

    Supported intents:
    - reattempt
    - address_update
    - prepaid
    - rto_request

    This function only extracts information.
    It never executes TMS actions.
    """

    intent = state.get("intent", "other")
    message = state.get("latest_message", "").strip()

    # Unsupported intent.
    if intent not in REQUIRED_FIELDS:
        return {
            "missing_fields": [],
            "needs_clarification": False,
            "clarification_question": None,
        }

    # Empty message.
    if not message:
        return {
            "missing_fields": REQUIRED_FIELDS[intent],
            "needs_clarification": True,
            "clarification_question": (
                "Could you please share the required details?"
            ),
        }

    # Get current date and calculate reference dates.
    reference_date = get_current_date()

    tomorrow_date = calculate_relative_date(
        reference_date,
        1,
    )

    day_after_tomorrow_date = calculate_relative_date(
        reference_date,
        2,
    )

    yesterday_date = calculate_relative_date(
        reference_date,
        -1,
    )

    # Format previous conversation.
    history_text = format_conversation_history(
        state.get("messages", [])
    )

    # Preserve existing information.
    previous_details = {
        field: state.get(field)
        for field in [
            "reattempt_date",
            "reattempt_slot",
            "address_line1",
            "landmark",
            "city",
            "pincode",
            "payment_mode",
            "rto_reason",
        ]
        if state.get(field) is not None
    }

    # -----------------------------------------------------
    # LLM extraction prompt
    # -----------------------------------------------------

    prompt = f"""
You are the information extraction component of RescueFlow AI.

Extract customer information from the latest message and
previous conversation.

Return a structured JSON object with these fields:

reattempt_date
reattempt_slot
address_line1
landmark
city
pincode
payment_mode
rto_reason
missing_fields
needs_clarification
clarification_question

CUSTOMER INTENT:
{intent}

CURRENT DATE:
{reference_date}

TOMORROW:
{tomorrow_date}

DAY AFTER TOMORROW:
{day_after_tomorrow_date}

YESTERDAY:
{yesterday_date}

TIMEZONE:
Asia/Kolkata

PREVIOUS CONVERSATION:
{history_text}

PREVIOUSLY COLLECTED DETAILS:
{previous_details}

LATEST CUSTOMER MESSAGE:
{message}

EXTRACTION RULES:

1. Extract only information provided by the customer.
2. Never invent customer information.
3. Use previous conversation when relevant.
4. Preserve previously collected details unless corrected.
5. Dates must use YYYY-MM-DD format.
6. "today" means CURRENT DATE.
7. "tomorrow" means TOMORROW.
8. "day after tomorrow" means DAY AFTER TOMORROW.
9. Interpret Hindi and Hinglish relative dates using context.
10. If "kal" is ambiguous, ask for clarification.
11. Never return relative date words instead of YYYY-MM-DD.
12. Delivery slots must be morning, afternoon or evening.
13. Map "subah" to morning.
14. Map "dopahar" to afternoon.
15. Map "shaam" to evening.
16. Extract the actual address supplied by the customer.
17. Landmark is optional.
18. Pincode must contain exactly six digits.
19. Do not invent a city from a pincode.
20. Set payment_mode to prepaid only when requested.
21. Extract RTO reason only when provided.
22. Do not assume customer confirmation.
23. Do not claim that payment succeeded.
24. Do not claim that a TMS action was executed.

REQUIRED FIELDS:

For reattempt:
- reattempt_date
- reattempt_slot

For address_update:
- address_line1
- city
- pincode

For prepaid:
- payment_mode

For rto_request:
- No mandatory extraction fields.

If required fields are missing, list them in missing_fields.

Return only the structured result.
"""

    # -----------------------------------------------------
    # 8. Invoke LLM and validate output
    # -----------------------------------------------------

    try:
        result = extraction_llm.invoke(prompt)

        if isinstance(result, ExtractedDetails):
            data = result.model_dump()

        elif isinstance(result, dict):
            data = ExtractedDetails.model_validate(
                result
            ).model_dump()

        else:
            raise ValueError(
                "Unexpected structured extraction result."
            )

        # -------------------------------------------------
        # 9. Merge previously collected details
        # -------------------------------------------------

        preserved_fields = [
            "reattempt_date",
            "reattempt_slot",
            "address_line1",
            "landmark",
            "city",
            "pincode",
            "payment_mode",
            "rto_reason",
        ]

        for field in preserved_fields:
            if not data.get(field) and state.get(field):
                data[field] = state[field]

        # Deterministic date and slot handling.
        # An explicit weekday in the latest message takes priority over
        # an LLM date or an older date stored in conversation state.
        if intent == "reattempt":
            weekday_date = extract_weekday_date(
                message,
                reference_date,
            )

            if weekday_date:
                data["reattempt_date"] = weekday_date

            slot = extract_simple_slot(message)
            if slot:
                data["reattempt_slot"] = slot

        # -------------------------------------------------
        # 10. Recalculate missing fields
        # -------------------------------------------------

        missing = []

        for field in REQUIRED_FIELDS[intent]:
            value = data.get(field)

            if value is None or not str(value).strip():
                missing.append(field)

        data["missing_fields"] = missing
        data["needs_clarification"] = bool(missing)

        if missing:
            field = missing[0]
            label = FIELD_LABELS.get(field, field)

            data["clarification_question"] = (
                f"Could you please provide your {label}?"
            )
        else:
            data["clarification_question"] = None

        return data

    # -----------------------------------------------------
    # 11. Safe fallback
    # -----------------------------------------------------

    except Exception as exc:
        print("\n--- EXTRACTION ERROR ---")
        print("Error type:", type(exc).__name__)
        print("Error details:", repr(exc))
        print("------------------------\n")

        fallback = build_fallback_result(state, intent)
        fallback["extraction_error"] = type(exc).__name__
        return fallback
