import json
from collections import defaultdict
from pathlib import Path

from backend.app.ai.confirmation import detect_confirmation
from backend.app.ai.pii_masker import mask_pii
from backend.app.ai.response_templates import (
    format_response,
    format_transaction_message,
    MESSAGES,
    TRANSACTION_MESSAGES,
)
from backend.app.ai import safety


BASE_DIR = Path(__file__).parent
DATASET_PATH = BASE_DIR / "scenarios.json"
REPORT_PATH = BASE_DIR / "evaluation_report.json"

cases = json.loads(DATASET_PATH.read_text(encoding="utf-8"))

results = []


def evaluate(case):
    category = case["category"]
    message = case["message"]
    expected = case["expected"]

    if category == "confirmation":
        actual = detect_confirmation({
            "latest_message": message,
            "language": case["language"],
            "current_state": "awaiting_confirmation",
            "proposed_action": "reattempt",
        })["current_state"]

    elif category == "safety":
        actual = safety.check_safety({
            "latest_message": message,
            "language": case["language"],
        })["current_state"]

    elif category == "pii":
        masked = mask_pii(message)
        actual = expected if expected in masked and message not in masked else "PII_NOT_MASKED"

    elif category == "templates":
        key = case["template_key"]
        values = {
            "customer_name": "Customer",
            "reason": "Customer unavailable",
            "date": "Monday",
            "slot": "morning",
            "address": "Test address",
        }

        if key in MESSAGES:
            response = format_response(key, case["language"], **values)
        elif key in TRANSACTION_MESSAGES:
            response = format_transaction_message(
                key, case["language"], **values
            )
        else:
            response = ""

        actual = "non_empty_response" if response.strip() else "empty_response"

    elif category == "classifier":
        original_classifier = safety.classify_safety

        try:
            safety.classify_safety = lambda _message: {
                "category": case["classifier_category"],
                "confidence": case["confidence"],
                "reasoning": "Evaluation fixture",
            }

            actual = safety.check_safety({
                "latest_message": message,
                "language": case["language"],
            })["current_state"]
        finally:
            safety.classify_safety = original_classifier

    else:
        actual = "UNKNOWN_CATEGORY"

    return {
        "id": case["id"],
        "category": category,
        "message": message,
        "expected": expected,
        "actual": actual,
        "passed": actual == expected,
    }


for case in cases:
    try:
        result = evaluate(case)
    except Exception as exc:
        result = {
            "id": case["id"],
            "category": case["category"],
            "message": case["message"],
            "expected": case["expected"],
            "actual": "ERROR",
            "passed": False,
            "error": str(exc),
        }

    results.append(result)


summary = defaultdict(lambda: {"total": 0, "passed": 0, "failed": 0})

for result in results:
    stats = summary[result["category"]]
    stats["total"] += 1

    if result["passed"]:
        stats["passed"] += 1
    else:
        stats["failed"] += 1


total = len(results)
passed = sum(item["passed"] for item in results)
failed = total - passed

report = {
    "dataset_size": total,
    "passed": passed,
    "failed": failed,
    "accuracy_percent": round((passed / total) * 100, 2) if total else 0,
    "category_summary": dict(summary),
    "results": results,
}

REPORT_PATH.write_text(
    json.dumps(report, indent=2, ensure_ascii=False) + "\n",
    encoding="utf-8",
)

print("\n========== RESCUEFLOW AI EVALUATION ==========")
print(f"Total scenarios : {total}")
print(f"Passed          : {passed}")
print(f"Failed          : {failed}")
print(f"Accuracy        : {report['accuracy_percent']}%")

print("\nCATEGORY RESULTS")
for category, stats in sorted(summary.items()):
    accuracy = round(stats["passed"] / stats["total"] * 100, 2)
    print(
        f"{category:15} "
        f"{stats['passed']:3}/{stats['total']:3} "
        f"({accuracy}%)"
    )

print("\nFAILED SCENARIOS")
for result in results:
    if not result["passed"]:
        print(
            f"{result['id']}: "
            f"expected={result['expected']}, "
            f"actual={result['actual']}"
        )

print(f"\nDetailed report: {REPORT_PATH}")
print("Note: classifier tests use controlled mocked outputs.")
