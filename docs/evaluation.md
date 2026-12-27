# RescueFlow AI – Evaluation Report

## 1. Overview

RescueFlow AI includes an evaluation harness containing 300 generated test scenarios to validate core customer-support workflows.

The scenarios cover five evaluation categories.

## 2. Evaluation Results

| Category | Scenarios | Passed | Pass Rate |
|---|---:|---:|---:|
| Confirmation handling | 60 | 60 | 100% |
| Safety handling | 60 | 60 | 100% |
| PII masking | 60 | 60 | 100% |
| Multilingual response templates | 60 | 60 | 100% |
| Classifier confidence and fallback | 60 | 60 | 100% |
| **Total** | **300** | **300** | **100%** |

These results represent the pass rate on the generated evaluation dataset, not real-world AI accuracy.

## 3. Evaluation Coverage

### Confirmation
- Positive and negative confirmations.
- English, Hindi, Hinglish and Tamil responses.
- Ambiguous customer responses.
- Confirmation only when an action is awaiting confirmation.

### Safety
- Customer opt-out requests.
- Human-agent requests.
- Known abusive expressions.
- Multilingual safety responses.

### Privacy
- Phone number masking.
- Email masking.
- Pincode masking.
- AWB masking.
- Safe error-message handling.

### Multilingual responses
- English.
- Hindi.
- Hinglish.
- Tamil.
- Delivery, payment, address and safety response templates.

### Classifier confidence
- Confidence threshold handling.
- Uncertain classifications.
- Unknown categories.
- Safe human-handover fallbacks.

Classifier confidence scenarios use controlled mocked outputs. They do not measure live LLM classification accuracy.

## 4. Running the Evaluation

From the repository root:

```bash
PYTHONPATH=. python backend/evaluation/run_evaluation.py
eof
