import pytest

from backend.app.ai.response_templates import (
    format_response,
    format_field_question,
    format_transaction_message,
    normalize_language,
)


@pytest.mark.parametrize(
    "language",
    ["english", "hindi", "hinglish", "tamil"],
)
def test_opening_message_exists_for_all_languages(language):
    result = format_response(
        "opening",
        language,
        customer_name="Test Customer",
        reason="Customer unavailable",
    )
    assert result
    assert "Test Customer" in result


@pytest.mark.parametrize(
    "language",
    ["english", "hindi", "hinglish", "tamil"],
)
@pytest.mark.parametrize(
    "field",
    [
        "reattempt_date",
        "reattempt_slot",
        "address_line1",
        "city",
        "pincode",
        "payment_mode",
    ],
)
def test_field_questions_exist_for_all_languages(language, field):
    assert format_field_question(field, language)


@pytest.mark.parametrize(
    "language",
    ["english", "hindi", "hinglish", "tamil"],
)
@pytest.mark.parametrize(
    "key",
    [
        "reattempt_success",
        "address_success",
        "prepaid_pending",
        "rto_success",
        "opt_out_success",
        "action_verification_pending",
    ],
)
def test_transaction_messages_exist_for_all_languages(language, key):
    result = format_transaction_message(
        key,
        language,
        date="2026-12-28",
        slot="afternoon",
    )
    assert result


def test_unknown_language_defaults_to_english():
    assert normalize_language("unknown") == "english"


def test_prepaid_message_does_not_claim_payment_completed():
    result = format_transaction_message("prepaid_pending", "english")
    assert "pending" in result.lower()
    assert "completed" not in result.lower()
