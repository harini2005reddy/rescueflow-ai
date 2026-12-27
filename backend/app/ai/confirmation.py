
import re
import unicodedata

from backend.app.ai.state import ConversationState
from backend.app.ai.response_templates import format_transaction_message


YES_PHRASES = [
    # English
    "yes",
    "yes please",
    "yeah",
    "yep",
    "sure",
    "confirm",
    "confirmed",
    "go ahead",
    "please proceed",
    "please do",
    "hanji",
    "do it",
    "okay",
    "ok",

    # Hinglish
    "haan",
    "han",
    "haan ji",
    "ha bilkul",
    "kar do",
    "theek hai",
    "thik hai",
    "bilkul",
    "ji haan",

    # Hindi
    "हाँ",
    "हां",
    "जी हाँ",
    "जी हां",
    "बिल्कुल",
    "ठीक है",
    "कर दीजिए",
    "पक्का",

    # Tamil
    "ஆம்",
    "ஆமாம்",
    "சரி",
    "செய்யுங்கள்",
    "உறுதி",
]


NO_PHRASES = [
    # English
    "no",
    "no thanks",
    "no please",
    "don't",
    "do not",
    "cancel",
    "not now",
    "stop",
    "reject",
    "i don't agree",

    # Hinglish
    "nahi",
    "nahin",
    "mat karo",
    "cancel karo",
    "nahi chahiye",

    # Hindi
    "नहीं",
    "नही",
    "मत करो",
    "रद्द करो",
    "नहीं चाहिए",
    "मत कीजिए",

    # Tamil
    "இல்லை",
    "வேண்டாம்",
    "செய்ய வேண்டாம்",
    "ரத்து செய்யுங்கள்",
]


UNCERTAIN_PHRASES = [
    "maybe",
    "I am not sure",
    "not sure",
    "unsure",
    "okay maybe",
    "shayad",
    "सोचकर बताऊँगा",
    "பிறகு சொல்கிறேன்",
]


def normalize_message(message: str) -> str:
    """Normalize customer response."""
    message = unicodedata.normalize("NFKC", message)
    message = message.casefold().strip()
    message = re.sub(r"\s+", " ", message)
    return message


def matches_phrase(message: str, phrases: list[str]) -> bool:
    """Match complete confirmation phrases."""
    for phrase in phrases:
        phrase = normalize_message(phrase)

        pattern = (
            r"(?<!\w)"
            + re.escape(phrase)
            + r"(?!\w)"
        )

        if re.search(pattern, message):
            return True

    return False


def detect_confirmation(
    state: ConversationState,
) -> dict:
    """
    Detect customer confirmation only when an action
    is explicitly awaiting confirmation.

    Does not execute TMS actions.
    """

    message = normalize_message(
        state.get("latest_message", "")
    )

    proposed_action = state.get("proposed_action")

    # No pending action means a yes/no message is not confirmation.
    if not proposed_action:
        return {
            "action_confirmed": False,
            "current_state": "intent_detection",
        }

    # Require an explicit confirmation-pending state.
    if state.get("current_state") != "awaiting_confirmation":
        return {
            "action_confirmed": False,
            "current_state": "intent_detection",
        }

    if not message:
        return {
            "action_confirmed": False,
            "current_state": "awaiting_confirmation",
        }

    # Uncertain responses must not be mistaken for confirmation.
    if matches_phrase(message, UNCERTAIN_PHRASES):
        return {
            "action_confirmed": False,
            "current_state": "awaiting_confirmation",
            "response": format_transaction_message(
                "confirmation_unclear", state.get("language", "english")
            ),
        }

    # Negative responses take priority over positive matches.
    if matches_phrase(message, NO_PHRASES):
        return {
            "action_confirmed": False,
            "current_state": "action_rejected",
            "response": format_transaction_message(
                "confirmation_rejected", state.get("language", "english")
            ),
        }

    if matches_phrase(message, YES_PHRASES):
        return {
            "action_confirmed": True,
            "current_state": "action_confirmed",
            "response": format_transaction_message(
                "confirmation_accepted", state.get("language", "english")
            ),
        }

    # Ambiguous response: ask for explicit confirmation.
    return {
        "action_confirmed": False,
        "current_state": "awaiting_confirmation",
        "response": format_transaction_message(
            "confirmation_unclear", state.get("language", "english")
        ),
    }
