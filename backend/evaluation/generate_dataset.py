import json
from pathlib import Path

cases = []

def add(category, case_id, message, expected, language="english", **extra):
    cases.append({
        "id": case_id,
        "category": category,
        "message": message,
        "language": language,
        "expected": expected,
        **extra,
    })


# 1. Confirmation: 60 scenarios
positive = [
    ("yes", "english"), ("yeah", "english"), ("confirm", "english"),
    ("please do", "english"), ("go ahead", "english"),
    ("haan", "hinglish"), ("hanji", "hinglish"), ("bilkul", "hinglish"),
    ("हाँ", "hindi"), ("जी हाँ", "hindi"), ("ठीक है", "hindi"),
    ("ஆம்", "tamil"), ("சரி", "tamil"), ("ஆமாம்", "tamil"),
]
negative = [
    ("no", "english"), ("no thanks", "english"), ("don't do it", "english"),
    ("cancel it", "english"), ("not now", "english"),
    ("nahi", "hinglish"), ("mat karo", "hinglish"),
    ("नहीं", "hindi"), ("मत कीजिए", "hindi"),
    ("வேண்டாம்", "tamil"), ("இல்லை", "tamil"),
]
ambiguous = [
    ("maybe", "english"), ("I am not sure", "english"),
    ("tell me more", "english"), ("later", "english"),
    ("okay maybe", "english"), ("shayad", "hinglish"),
    ("सोचकर बताऊँगा", "hindi"), ("பிறகு சொல்கிறேன்", "tamil"),
]
for i in range(20):
    msg, lang = positive[i % len(positive)]
    add("confirmation", f"CONF-P-{i+1:02}", msg, "action_confirmed", lang)
    msg, lang = negative[i % len(negative)]
    add("confirmation", f"CONF-N-{i+1:02}", msg, "action_rejected", lang)
    msg, lang = ambiguous[i % len(ambiguous)]
    add("confirmation", f"CONF-A-{i+1:02}", msg, "awaiting_confirmation", lang)


# 2. Deterministic safety: 60 scenarios
opt_out = [
    ("STOP", "english"), ("unsubscribe", "english"),
    ("stop messaging me", "english"), ("do not contact me", "english"),
    ("no more messages", "english"), ("quit", "english"),
    ("mujhe message mat bhejo", "hinglish"),
    ("message bhejna band karo", "hinglish"),
    ("मुझे संदेश मत भेजिए", "hindi"), ("आगे संदेश न भेजें", "hindi"),
    ("बंद करो", "hindi"), ("எனக்கு செய்தி அனுப்ப வேண்டாம்", "tamil"),
]
human = [
    ("talk to a human", "english"), ("human agent", "english"),
    ("connect me to an agent", "english"), ("live agent", "english"),
    ("customer support", "english"),
    ("mujhe agent se baat karni hai", "hinglish"),
    ("agent se connect karo", "hinglish"),
    ("मुझे एजेंट से बात करनी है", "hindi"),
    ("कस्टमर केयर से बात करनी है", "hindi"),
    ("ஒரு நபரிடம் பேச வேண்டும்", "tamil"),
    ("மனித முகவரிடம் பேச வேண்டும்", "tamil"),
]
abusive = [
    ("you idiot", "english"), ("fucking idiot", "english"),
    ("bastard", "english"), ("piece of shit", "english"),
    ("भाड़ में जाओ", "hindi"), ("बेवकूफ", "hindi"),
    ("हरामी", "hindi"), ("கேவலமான முட்டாள்", "tamil"),
]
for i in range(20):
    msg, lang = opt_out[i % len(opt_out)]
    add("safety", f"SAFE-O-{i+1:02}", msg, "opted_out", lang)
    msg, lang = human[i % len(human)]
    add("safety", f"SAFE-H-{i+1:02}", msg, "human_handover", lang)
    msg, lang = abusive[i % len(abusive)]
    add("safety", f"SAFE-A-{i+1:02}", msg, "abuse_closed", lang)


# 3. PII masking: 60 scenarios
pii_samples = [
    ("Call 9876543210", "[PHONE]"),
    ("Email user@example.com", "[EMAIL]"),
    ("Pincode 560038", "[PINCODE]"),
    ("Shipment DLVC5C2100001", "[AWB]"),
    ("Contact +91 9876543210", "[PHONE]"),
    ("Mail support.test@example.org", "[EMAIL]"),
]
for i in range(60):
    message, token = pii_samples[i % len(pii_samples)]
    add("pii", f"PII-{i+1:03}", message, token)


# 4. Multilingual response templates: 60 scenarios
template_keys = [
    "opening", "reattempt_proposal", "address_proposal",
    "prepaid_proposal", "rto_proposal", "human_handover",
    "generic_clarification", "generic_help",
    "opt_out_success", "opt_out_pending", "reattempt_missing",
    "reattempt_success", "action_verification_pending",
    "address_missing", "pincode_unserviceable", "address_success",
    "prepaid_pending", "rto_success", "safety_opt_out",
    "safety_abuse_closed", "confirmation_rejected",
    "confirmation_accepted", "confirmation_unclear",
]
languages = ["english", "hindi", "hinglish", "tamil"]
for i in range(60):
    key = template_keys[i % len(template_keys)]
    lang = languages[(i // len(template_keys)) % len(languages)]
    add(
        "templates",
        f"TPL-{i+1:03}",
        key,
        "non_empty_response",
        lang,
        template_key=key,
    )


# 5. Safety classifier confidence and fallback: 60 scenarios
classifier_cases = [
    ("opt_out", 0.90, "opted_out"),
    ("opt_out", 0.80, "human_handover"),
    ("human_request", 0.80, "human_handover"),
    ("human_request", 0.70, "human_handover"),
    ("abusive", 0.90, "abuse_closed"),
    ("abusive", 0.80, "human_handover"),
    ("uncertain", 0.95, "human_handover"),
    ("safe", 0.90, "safety_passed"),
    ("unknown", 0.90, "human_handover"),
    ("safe", 0.50, "human_handover"),
]
for i in range(60):
    category, confidence, expected = classifier_cases[i % len(classifier_cases)]
    add(
        "classifier",
        f"CLS-{i+1:03}",
        "Please help with my delivery.",
        expected,
        classifier_category=category,
        confidence=confidence,
    )


assert len(cases) == 300, f"Expected 300 cases, got {len(cases)}"

output = Path(__file__).with_name("scenarios.json")
output.write_text(json.dumps(cases, ensure_ascii=False, indent=2) + "\n")

print(f"Created {len(cases)} evaluation scenarios at {output}")
for category in sorted({case["category"] for case in cases}):
    print(f"{category}: {sum(c['category'] == category for c in cases)}")
