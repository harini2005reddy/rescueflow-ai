import re


EMAIL_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)

PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)"
)

PINCODE_PATTERN = re.compile(
    r"(?<!\d)\d{6}(?!\d)"
)

AWB_PATTERN = re.compile(
    r"\b(?:DLV|NDR)[A-Z0-9]{7,}\b",
    re.IGNORECASE,
)


def mask_pii(
    value: str,
    *,
    mask_phone: bool = True,
    mask_email: bool = True,
    mask_pincode: bool = True,
    mask_awb: bool = True,
) -> str:
    """Mask common sensitive identifiers in text."""

    if not isinstance(value, str) or not value:
        return value

    masked = value

    if mask_email:
        masked = EMAIL_PATTERN.sub("[EMAIL]", masked)

    if mask_phone:
        masked = PHONE_PATTERN.sub("[PHONE]", masked)

    if mask_pincode:
        masked = PINCODE_PATTERN.sub("[PINCODE]", masked)

    if mask_awb:
        masked = AWB_PATTERN.sub("[AWB]", masked)

    return masked


def safe_error_message(value: object) -> str:
    """Return a bounded, PII-masked error message."""

    return mask_pii(str(value))[:300]
