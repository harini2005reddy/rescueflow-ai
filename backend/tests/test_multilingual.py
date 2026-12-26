from types import SimpleNamespace

import pytest

from backend.app.ai import intent_detector
from backend.app.ai import confirmation
from backend.app.ai import safety


@pytest.mark.parametrize(
    "message,expected_intent,expected_language",
    [
        ("Please deliver my package tomorrow.", "reattempt", "english"),
        ("Kal delivery kar do.", "reattempt", "hinglish"),
        ("कल डिलीवरी कर दीजिए।", "reattempt", "hindi"),
        ("நாளை டெலிவரி செய்யுங்கள்.", "reattempt", "tamil"),
        ("Mera address galat hai, change kar do.", "address_update", "hinglish"),
        ("मेरा पता गलत है, बदल दीजिए।", "address_update", "hindi"),
        ("My address is incorrect.", "address_update", "english"),
        ("Online payment karna hai.", "prepaid", "hinglish"),
        ("ऑनलाइन पेमेंट करना है।", "prepaid", "hindi"),
        ("I want to pay online.", "prepaid", "english"),
        ("Order wapas bhej do.", "rto_request", "hinglish"),
        ("मेरा ऑर्डर वापस भेज दीजिए।", "rto_request", "hindi"),
        ("I don't want this package. Return it.", "rto_request", "english"),
        ("எனது பார்சல் எங்கே?", "tracking", "tamil"),
    ],
)
def test_multilingual_intent_classification(
    monkeypatch,
    message,
    expected_intent,
    expected_language,
):
    monkeypatch.setattr(
        intent_detector,
        "intent_llm",
        SimpleNamespace(
            invoke=lambda prompt: intent_detector.IntentResult(
                intent=expected_intent,
                language=expected_language,
                confidence=0.98,
                needs_human=False,
                reasoning="Supported customer request.",
            )
        ),
    )

    result = intent_detector.detect_intent({
        "latest_message": message,
        "messages": [],
    })

    assert result["intent"] == expected_intent
    assert result["language"] == expected_language
    assert result["requires_human"] is False


@pytest.mark.parametrize(
    "message",
    [
        "yes",
        "haan",
        "हाँ",
        "ஆம்",
    ],
)
def test_multilingual_positive_confirmation(message):
    result = confirmation.detect_confirmation({
        "latest_message": message,
        "current_state": "awaiting_confirmation",
        "proposed_action": "reattempt",
    })

    assert result["action_confirmed"] is True
    assert result["current_state"] == "action_confirmed"


@pytest.mark.parametrize(
    "message",
    [
        "no",
        "nahi",
        "नहीं",
        "இல்லை",
    ],
)
def test_multilingual_negative_confirmation(message):
    result = confirmation.detect_confirmation({
        "latest_message": message,
        "current_state": "awaiting_confirmation",
        "proposed_action": "reattempt",
    })

    assert result["action_confirmed"] is False
    assert result["current_state"] == "action_rejected"


@pytest.mark.parametrize(
    "message",
    [
        "STOP",
        "mujhe message mat bhejo",
        "मुझे मैसेज मत भेजो",
        "बंद करो",
        "मैसेज बंद करो",
        "संदेश बंद करें",
        "संदेश बंद करो",
        "आगे संदेश न भेजें",
        "எனக்கு செய்தி அனுப்ப வேண்டாம்",
    ],
)
def test_multilingual_opt_out(message):
    result = safety.check_safety({
        "latest_message": message,
    })

    assert result["current_state"] == "opted_out"
    assert result["is_opted_out"] is True


@pytest.mark.parametrize(
    "message",
    [
        "I want to talk to a human agent",
        "mujhe agent se baat karni hai",
        "मुझे एजेंट से बात करनी है",
        "ஒரு நபரிடம் பேச வேண்டும்",
    ],
)
def test_multilingual_human_handover(message):
    result = safety.check_safety({
        "latest_message": message,
    })

    assert result["current_state"] == "human_handover"
    assert result["requires_human"] is True



@pytest.mark.parametrize(
    "message",
    [
        "बंद करो",
        "मैसेज बंद करो",
        "संदेश बंद करें",
        "मुझे मैसेज मत भेजो",
    ],
)
def test_hindi_opt_out_returns_hindi_response(message):
    result = safety.check_safety({
        "latest_message": message,
        "language": "hindi",
    })

    assert result["current_state"] == "opted_out"
    assert "अनसब्सक्राइब" in result["response"]
