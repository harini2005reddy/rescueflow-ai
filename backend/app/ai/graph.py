
from langgraph.graph import StateGraph, START, END

from backend.app.ai.state import ConversationState
from backend.app.ai.safety import check_safety
from backend.app.ai.intent_detector import detect_intent
from backend.app.ai.confirmation import detect_confirmation
from backend.app.ai.extractor import extract_customer_details


# ---------------------------------------------------------
# 1. Start routing
# ---------------------------------------------------------

def route_at_start(state: ConversationState) -> str:
    """
    Check pending confirmation or clarification
    before starting a new intent.
    """

    if (
        state.get("current_state") == "awaiting_confirmation"
        and state.get("proposed_action")
    ):
        return "confirmation"

    return "safety"


# ---------------------------------------------------------
# 2. Safety node
# ---------------------------------------------------------

def safety_node(state: ConversationState) -> dict:
    """Run safety checks without losing pending clarification state."""

    result = check_safety(state)

    # Preserve the pending intent when a customer answers
    # a clarification question. Safety checks still run first.
    if (
        state.get("current_state") == "awaiting_details"
        and result.get("current_state") == "safety_passed"
    ):
        result["current_state"] = "awaiting_details"

    return result


# ---------------------------------------------------------
# 3. Intent detection node
# ---------------------------------------------------------

SUPPORTED_INTENTS = {
    "reattempt",
    "address_update",
    "prepaid",
    "rto_request",
}


def intent_node(state: ConversationState) -> dict:
    """
    Detect customer intent.

    If the customer is answering a clarification question,
    retain the original intent instead of classifying
    the short reply as a new intent.
    """

    if (
        state.get("current_state") == "awaiting_details"
        and state.get("intent") in SUPPORTED_INTENTS
    ):
        return {
            "intent": state["intent"],
            "requires_human": False,
            "current_state": "intent_detected",
        }

    return detect_intent(state)


# ---------------------------------------------------------
# 4. Extraction node
# ---------------------------------------------------------

def extraction_node(state: ConversationState) -> dict:
    """Extract customer details for the detected intent."""

    return extract_customer_details(state)


# ---------------------------------------------------------
# 5. Action proposal node
# ---------------------------------------------------------

def action_proposal_node(state: ConversationState) -> dict:
    """
    Prepare a customer-facing action proposal.

    This node does not execute any TMS action.
    It only asks the customer for confirmation.
    """

    intent = state.get("intent")

    if intent == "reattempt":

        response = (
            f"We can arrange another delivery attempt for "
            f"{state.get('reattempt_date')} "
            f"during the {state.get('reattempt_slot')} slot. "
            "Would you like me to confirm this request?"
        )

    elif intent == "address_update":

        address = state.get("address_line1", "")
        landmark = state.get("landmark")
        city = state.get("city", "")
        pincode = state.get("pincode", "")

        address_text = f"{address}, "

        if landmark:
            address_text += f"near {landmark}, "

        address_text += f"{city} - {pincode}"

        response = (
            f"Would you like me to update your delivery "
            f"address to: {address_text}?"
        )

    elif intent == "prepaid":

        response = (
            "Would you like to switch this order "
            "from Cash on Delivery to prepaid payment?"
        )

    elif intent == "rto_request":

        response = (
            "Are you sure you want to cancel the delivery "
            "and request that the shipment be returned "
            "to the seller?"
        )

    else:

        return {
            "current_state": "intent_detected",
            "response": (
                "Could you please explain how I can help "
                "with your delivery?"
            ),
        }

    return {
        "proposed_action": intent,
        "action_confirmed": False,
        "response": response,
        "current_state": "awaiting_confirmation",
    }


# ---------------------------------------------------------
# 6. Confirmation node
# ---------------------------------------------------------

def confirmation_node(state: ConversationState) -> dict:
    """
    Evaluate the customer's response.

    This node does not execute TMS writes.
    """

    return detect_confirmation(state)


# ---------------------------------------------------------
# 7. Human handover node
# ---------------------------------------------------------

def human_handover_node(state: ConversationState) -> dict:
    """Prepare a human support handover."""

    reason = state.get(
        "handover_reason",
        "Human assistance is required.",
    )

    return {
        "requires_human": True,
        "handover_reason": reason,
        "response": (
            "Your conversation needs assistance from our "
            "support team. We are transferring it to a "
            "human agent."
        ),
        "current_state": "human_handover",
    }


# ---------------------------------------------------------
# 8. Clarification node
# ---------------------------------------------------------

def clarification_node(state: ConversationState) -> dict:
    """Ask the customer for the next missing field."""

    question = state.get(
        "clarification_question",
        "Could you please provide the missing information?",
    )

    return {
        "response": question,
        "current_state": "awaiting_details",
        "needs_clarification": True,
    }


# ---------------------------------------------------------
# 9. Conditional routing
# ---------------------------------------------------------

def route_after_safety(state: ConversationState) -> str:
    """Route safe messages and safe clarification replies to intent detection."""

    current_state = state.get("current_state")

    if current_state in {"safety_passed", "awaiting_details"}:
        return "intent"

    return "stop"


def route_after_intent(state: ConversationState) -> str:
    """Route detected intents."""

    if state.get("requires_human", False):
        return "human"

    if state.get("intent") in SUPPORTED_INTENTS:
        return "extract"

    return "stop"


def route_after_extraction(state: ConversationState) -> str:
    """Decide whether more information is needed."""

    if state.get("needs_clarification", False):
        return "clarification"

    return "proposal"


# ---------------------------------------------------------
# 10. Build conversation graph
# ---------------------------------------------------------

def build_conversation_graph():
    """Build the RescueFlow AI conversation workflow."""

    workflow = StateGraph(ConversationState)

    workflow.add_node(
        "safety_check",
        safety_node,
    )

    workflow.add_node(
        "intent_detection",
        intent_node,
    )

    workflow.add_node(
        "information_extraction",
        extraction_node,
    )

    workflow.add_node(
        "action_proposal",
        action_proposal_node,
    )

    workflow.add_node(
        "confirmation",
        confirmation_node,
    )

    workflow.add_node(
        "human_handover",
        human_handover_node,
    )

    workflow.add_node(
        "clarification",
        clarification_node,
    )

    # Start routing
    workflow.add_conditional_edges(
        START,
        route_at_start,
        {
            "confirmation": "confirmation",
            "safety": "safety_check",
        },
    )

    # Safety
    workflow.add_conditional_edges(
        "safety_check",
        route_after_safety,
        {
            "intent": "intent_detection",
            "stop": END,
        },
    )

    # Intent detection
    workflow.add_conditional_edges(
        "intent_detection",
        route_after_intent,
        {
            "human": "human_handover",
            "extract": "information_extraction",
            "stop": END,
        },
    )

    # Information extraction
    workflow.add_conditional_edges(
        "information_extraction",
        route_after_extraction,
        {
            "clarification": "clarification",
            "proposal": "action_proposal",
        },
    )

    # Customer clarification
    workflow.add_edge(
        "clarification",
        END,
    )

    # Action proposal
    workflow.add_edge(
        "action_proposal",
        END,
    )

    # Confirmation
    workflow.add_edge(
        "confirmation",
        END,
    )

    # Human handover
    workflow.add_edge(
        "human_handover",
        END,
    )

    return workflow.compile()


# ---------------------------------------------------------
# 11. Graph instance
# ---------------------------------------------------------

conversation_graph = build_conversation_graph()


def process_message(state: ConversationState) -> dict:
    """Process one customer message through LangGraph."""

    return conversation_graph.invoke(state)
