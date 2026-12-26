from backend.app.ai.pii_masker import mask_pii, safe_error_message


def test_masks_phone_number():
    assert mask_pii("Call me at 9876543210") == "Call me at [PHONE]"


def test_masks_email():
    assert mask_pii("Email harini@example.com") == "Email [EMAIL]"


def test_masks_pincode():
    assert mask_pii("Delivery pincode is 560038") == "Delivery pincode is [PINCODE]"


def test_masks_awb():
    assert mask_pii("Shipment DLVC5C2100001") == "Shipment [AWB]"


def test_masks_multiple_pii_values():
    sample = (
        "Call 9876543210, email harini@example.com, "
        "pincode 560038, AWB DLVC5C2100001"
    )
    assert mask_pii(sample) == (
        "Call [PHONE], email [EMAIL], "
        "pincode [PINCODE], AWB [AWB]"
    )


def test_preserves_text_without_pii():
    sample = "Your delivery is scheduled for Monday afternoon."
    assert mask_pii(sample) == sample


def test_can_preserve_pincode_for_address_extraction():
    sample = "My new delivery pincode is 560038"
    assert mask_pii(sample, mask_pincode=False) == sample


def test_safe_error_message_masks_pii():
    error = "Failed for 9876543210, harini@example.com"
    result = safe_error_message(error)

    assert "[PHONE]" in result
    assert "[EMAIL]" in result
    assert "9876543210" not in result
    assert "harini@example.com" not in result
