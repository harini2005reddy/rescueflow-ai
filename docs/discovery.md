# Dellivery NDR Rescue — Discovery

## 1. Problem and users

A Non-Delivery Report (NDR) is generated when a delivery attempt fails. Failed deliveries create additional operational work, increase delivery costs, delay customer orders, and can eventually result in Return to Origin (RTO).

**Primary users**
- Customers who missed a delivery or need to correct delivery details.
- Delivery operations teams managing failed shipments.
- Customer support agents handling exceptions and escalations.

**Current process**
1. A courier records a failed delivery attempt.
2. The TMS creates an NDR containing the failure reason and shipment details.
3. Operations or support contacts the customer.
4. The customer provides instructions or requests another attempt.
5. Operations updates the TMS and monitors the outcome.

RescueFlow AI aims to automate the customer interaction and appropriate TMS updates while preserving human escalation.

## 2. Proposed solution

RescueFlow AI is an AI-assisted NDR recovery platform with a multilingual customer conversation workflow and an operations dashboard.

The system:
- Retrieves open NDR records from the TMS.
- Generates an opening message based on the delivery failure reason.
- Supports English, Hindi, Hinglish and Tamil response templates.
- Collects information for reattempts and address corrections.
- Checks pincode serviceability.
- Supports prepaid conversion and RTO requests.
- Requests explicit customer confirmation before supported actions.
- Writes supported actions back to the TMS.
- Handles STOP, abusive messages and human handover.
- Masks selected PII before LLM prompts and sanitizes error logging.
- Maintains shipment and conversation activity in the operations dashboard.

## 3. Success metrics

| Metric | Measurement |
|---|---|
| Contact rate | Customers successfully engaged / eligible NDRs |
| Resolution rate | Conversations reaching a resolved outcome / engaged conversations |
| Rescue rate | Failed shipments successfully recovered / eligible NDRs |
| Time to resolve | Time from conversation start to outcome |
| TMS write accuracy | Correctly verified TMS actions / attempted actions |
| Customer opt-out compliance | Opt-out requests correctly handled |
| Cost per rescue | Total AI and communication cost / rescued shipments |

These are target evaluation metrics; production performance figures have not yet been established.

## 4. Scope

**In scope**
- TMS NDR retrieval and shipment lookup.
- Multilingual customer conversation handling.
- Delivery reattempt scheduling.
- Address update and pincode serviceability checks.
- Prepaid payment initiation.
- RTO request handling.
- Customer confirmation and safety controls.
- Human handover state.
- One-time persistent reminder workflow with simulated delivery.
- Operations dashboard and conversation history.
- Evaluator-compatible conversation APIs.

**Out of scope for this implementation**
- Verified live WhatsApp message delivery.
- Actual payment collection or payment settlement.
- Refunds, discounts or compensation promises.
- Autonomous resolution of cases requiring human judgment.
- Claims of production-scale performance without evaluation evidence.

## 5. Risks and mitigations

| Risk | Mitigation |
|---|---|
| TMS timeout or intermittent server errors | Retry/backoff, rate limiting and idempotency keys |
| Duplicate TMS writes | Idempotency-aware action execution and verification |
| Incorrect delivery scheduling | Date/slot validation and explicit customer confirmation |
| Unsupported delivery pincode | TMS serviceability check |
| Customer privacy exposure | PII masking in selected LLM prompts and sanitized logs |
| Abusive or unsafe conversations | Safety classification, closure and human handover |
| Opt-out violations | STOP detection and local conversation opt-out state |
| AI misunderstanding | Structured extraction, confirmation and escalation |
| Reminder delivery assumptions | Clearly mark reminder workflow as simulated until a messaging provider is integrated |

## 6. Evaluation plan

Validate evaluator conversation start and message endpoints using real sandbox NDR records. Test supported languages, failure reasons, confirmation, safety, opt-out, TMS write-back and failure handling. Measure resolution accuracy and cost per rescue using a representative evaluation dataset before making performance claims.
