
from typing import TypedDict, Optional, Literal


class ConversationState(TypedDict, total=False):

    # Conversation identity
    conversation_id: str
    awb: str
    customer_name: str

    # Conversation messages
    messages: list[dict[str, str]]
    latest_message: str
    response: str

    # Language and intent
    language: Literal[
        "english",
        "hindi",
        "hinglish",
        "tamil",
    ]
    intent: str
    ndr_reason: str

    # Reattempt information
    reattempt_date: Optional[str]
    reattempt_slot: Optional[str]

    # Address information
    address_line1: Optional[str]
    landmark: Optional[str]
    city: Optional[str]
    pincode: Optional[str]

    # Payment and RTO information
    payment_mode: Optional[str]
    rto_reason: Optional[str]

    # Proposed action and confirmation
    proposed_action: Optional[str]
    action_confirmed: bool
    action_result: Optional[dict]

    # Extraction tracking
    missing_fields: list[str]
    needs_clarification: bool
    clarification_question: Optional[str]

    # Safety and escalation
    is_opted_out: bool
    is_abusive: bool
    requires_human: bool
    handover_reason: Optional[str]

    # Workflow tracking
    current_state: str
