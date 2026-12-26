
import re
import unicodedata

from backend.app.ai.state import ConversationState
from backend.app.ai.safety_classifier import classify_safety
from backend.app.ai.response_templates import (
    format_response,
    format_transaction_message,
)


def normalize_message(message: str) -> str:
    """Normalize text while preserving Unicode scripts."""
    message = unicodedata.normalize("NFKC", message)
    message = message.casefold().strip()
    message = re.sub(r"\s+", " ", message)
    return message


def contains_phrase(message: str, phrases: list[str]) -> bool:
    """Match complete phrases without accidental substring matches."""
    for phrase in phrases:
        phrase = normalize_message(phrase)
        pattern = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"

        if re.search(pattern, message):
            return True

    return False


def detect_opt_out(message: str) -> bool:
    """Detect explicit requests to stop receiving notifications."""

    normalized = normalize_message(message)

    exact_commands = {
        "stop",
        "unsubscribe",
        "opt out",
        "optout",
        "quit",
        "cancel messages",
        "stop messages",
        "end messages",

        # Hindi exact commands
        "बंद करो",
        "मैसेज बंद करो",
        "संदेश बंद करें",
        "संदेश बंद करो",
    }

    if normalized in exact_commands:
        return True

    phrases = [
        "stop messaging me",
        "stop sending messages",
        "do not message me",
        "don't message me",
        "do not contact me",
        "don't contact me",
        "unsubscribe me",
        "remove me from your list",
        "i do not want messages",
        "i don't want messages",
        "no more messages",
        "please stop contacting me",
        "stop contacting me",

        # Hinglish
        "mujhe message mat bhejo",
        "mujhe messages mat bhejo",
        "message bhejna band karo",
        "mujhe contact mat karo",

        # Hindi
        "मुझे मैसेज मत भेजो",
        "मुझे संदेश मत भेजिए",
        "मैसेज भेजना बंद करो",
        "मुझे संपर्क मत करें",
        "मुझे मैसेज मत भेजो",
        "मुझे संदेश मत भेजें",
        "आगे संदेश न भेजें",
        "आगे मैसेज न भेजें",
        "मुझे मैसेज न करें",

        # Tamil
        "செய்தி அனுப்புவதை நிறுத்துங்கள்",
        "எனக்கு செய்தி அனுப்ப வேண்டாம்",
        "தொடர்பு கொள்ள வேண்டாம்",
    ]

    return contains_phrase(normalized, phrases)


def detect_human_request(message: str) -> bool:
    """Detect explicit requests for human support."""

    normalized = normalize_message(message)

    phrases = [
        # English
        "human agent",
        "talk to human",
        "speak to human",
        "talk to a person",
        "speak to a person",
        "customer support",
        "customer service representative",
        "real person",
        "live agent",
        "human support",
        "connect me to an agent",
        "transfer me to an agent",

        # Hinglish
        "mujhe agent se baat karni hai",
        "mujhe kisi agent se baat karni hai",
        "mujhe insaan se baat karni hai",
        "mujhe kisi insaan se baat karni hai",
        "mujhe customer care se baat karni hai",
        "mujhe customer support se baat karni hai",
        "kisi person se baat karni hai",
        "agent se connect karo",
        "customer care se connect karo",

        # Hindi
        "मुझे इंसान से बात करनी है",
        "मुझे किसी व्यक्ति से बात करनी है",
        "किसी व्यक्ति से बात करवाओ",
        "मुझे एजेंट से बात करनी है",
        "कस्टमर केयर से बात करनी है",

        # Tamil
        "ஒரு நபரிடம் பேச வேண்டும்",
        "வாடிக்கையாளர் சேவையுடன் பேச வேண்டும்",
        "மனித முகவரிடம் பேச வேண்டும்",
    ]

    return contains_phrase(normalized, phrases)


def detect_abuse(message: str) -> bool:
    """Detect a limited set of known abusive expressions."""

    normalized = normalize_message(message)

    abusive_terms = [
        # English
        "fuck you",
        "fucking idiot",
        "you idiot",
        "you stupid",
        "bastard",
        "motherfucker",
        "son of a bitch",
        "shut the fuck up",
        "piece of shit",

        # Hindi
        "भाड़ में जाओ",
        "बेवकूफ",
        "हरामी",
        "कमीना",

        # Tamil
        "முட்டாள்",
    ]

    return contains_phrase(normalized, abusive_terms)


def build_opt_out_result(language: str = 'english') -> dict:
    return {
        "intent": "opt_out",
        "is_opted_out": True,
        "is_abusive": False,
        "requires_human": False,
        "handover_reason": None,
        "response": format_transaction_message(
            "safety_opt_out", language
        ),
        "current_state": "opted_out",
    }


def build_human_result(reason: str, language: str = 'english') -> dict:
    return {
        "is_opted_out": False,
        "is_abusive": False,
        "requires_human": True,
        "handover_reason": reason,
        "response": format_response("human_handover", language),
        "current_state": "human_handover",
    }


def build_abuse_result(language: str = 'english') -> dict:
    return {
        "is_opted_out": False,
        "is_abusive": True,
        "requires_human": False,
        "handover_reason": None,
        "response": format_transaction_message(
            "safety_abuse_closed", language
        ),
        "current_state": "abuse_closed",
    }


def check_safety(state: ConversationState) -> dict:
    """
    Two-layer safety classification.

    Layer 1: Deterministic rules.
    Layer 2: Multilingual LLM classifier.

    Uncertain results are handed over to human support.
    """

    language = state.get("language", "english")
    message = state.get("latest_message", "").strip()

    if not message:
        return {
            "current_state": "awaiting_message",
        }

    # Layer 1: Explicit opt-out.
    if detect_opt_out(message):
        return build_opt_out_result(language)

    # Layer 1: Known abusive expressions.
    if detect_abuse(message):
        return build_abuse_result(language)

    # Layer 1: Known human requests.
    if detect_human_request(message):
        return build_human_result(
            "Customer requested a human agent.", language
        )

    # Layer 2: LLM classification for less familiar expressions.
    result = classify_safety(message)

    category = result.get("category", "uncertain")
    confidence = result.get("confidence", 0.0)
    reasoning = result.get("reasoning", "No explanation provided.")

    # Invalid confidence must never be trusted.
    if (
        not isinstance(confidence, (int, float))
        or isinstance(confidence, bool)
        or not 0 <= confidence <= 1
    ):
        return build_human_result(
            "Invalid safety classifier confidence.", language
        )

    # LLM opt-out: require strong confidence.
    if category == "opt_out" and confidence >= 0.85:
        return build_opt_out_result(language)

    # LLM human-request classification.
    if category == "human_request" and confidence >= 0.75:
        return build_human_result(
            f"AI detected a human support request: {reasoning}", language
        )

    # LLM abuse classification: require strong confidence.
    if category == "abusive" and confidence >= 0.85:
        return build_abuse_result(language)

    # Uncertain or low-confidence classification.
    if category == "uncertain" or confidence < 0.75:
        return build_human_result(
            f"Safety classification uncertain: {reasoning}", language
        )

    # Normal customer message.
    if category == "safe":
        return {
            "is_opted_out": False,
            "is_abusive": False,
            "requires_human": False,
            "handover_reason": None,
            "current_state": "safety_passed",
        }

    # Unknown category: fail safely.
    return build_human_result(
        "Unrecognized safety classification.", language
    )
