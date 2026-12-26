from backend.app.ai import graph
from backend.app.ai import extractor


def test_safe_followup_preserves_awaiting_details(monkeypatch):
    monkeypatch.setattr(
        graph,
        "check_safety",
        lambda state: {
            "current_state": "safety_passed",
            "requires_human": False,
        },
    )

    state = {
        "current_state": "awaiting_details",
        "intent": "reattempt",
        "latest_message": "morning",
    }

    result = graph.safety_node(state)

    assert result["current_state"] == "awaiting_details"


def test_safe_followup_routes_to_intent():
    state = {
        "current_state": "awaiting_details",
        "intent": "reattempt",
    }

    assert graph.route_after_safety(state) == "intent"


def test_followup_preserves_original_intent(monkeypatch):
    monkeypatch.setattr(
        graph,
        "detect_intent",
        lambda state: {
            "intent": "other",
            "requires_human": False,
        },
    )

    state = {
        "current_state": "awaiting_details",
        "intent": "reattempt",
        "latest_message": "morning",
    }

    result = graph.intent_node(state)

    assert result["intent"] == "reattempt"
    assert result["current_state"] == "intent_detected"
    assert result["requires_human"] is False


def test_extraction_preserves_previously_collected_date(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        extractor,
        "extraction_llm",
        SimpleNamespace(
            invoke=lambda prompt: extractor.ExtractedDetails(
                reattempt_slot="morning",
            )
        ),
    )

    state = {
        "intent": "reattempt",
        "current_state": "awaiting_details",
        "latest_message": "morning",
        "reattempt_date": "2026-12-28",
        "messages": [
            {"role": "customer", "content": "Monday"},
            {"role": "assistant", "content": "Which time slot?"},
        ],
    }

    result = extractor.extract_customer_details(state)

    assert result["reattempt_date"] == "2026-12-28"
    assert result["reattempt_slot"] == "morning"
    assert result["missing_fields"] == []
    assert result["needs_clarification"] is False


def test_safety_opt_out_is_not_overwritten(monkeypatch):
    monkeypatch.setattr(
        graph,
        "check_safety",
        lambda state: {
            "intent": "opt_out",
            "is_opted_out": True,
            "current_state": "opted_out",
        },
    )

    state = {
        "current_state": "awaiting_details",
        "intent": "reattempt",
        "latest_message": "STOP",
    }

    result = graph.safety_node(state)

    assert result["current_state"] == "opted_out"
    assert result["is_opted_out"] is True


def test_safety_abuse_is_not_overwritten(monkeypatch):
    monkeypatch.setattr(
        graph,
        "check_safety",
        lambda state: {
            "is_abusive": True,
            "current_state": "abuse_closed",
        },
    )

    state = {
        "current_state": "awaiting_details",
        "intent": "address_update",
        "latest_message": "abusive message",
    }

    result = graph.safety_node(state)

    assert result["current_state"] == "abuse_closed"
    assert result["is_abusive"] is True
