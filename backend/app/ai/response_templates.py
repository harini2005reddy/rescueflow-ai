from typing import Any


SUPPORTED_LANGUAGES = {
    "english",
    "hindi",
    "hinglish",
    "tamil",
}


MESSAGES = {
    "opening": {
        "english": (
            "Hello {customer_name}, this is Dellivery support. "
            "We couldn't complete your delivery because: {reason}. "
            "Would you like another delivery attempt, an address update, "
            "or help with another option?"
        ),
        "hindi": (
            "नमस्ते {customer_name}, यह Dellivery सहायता टीम है। "
            "हम आपका पार्सल डिलीवर नहीं कर पाए क्योंकि: {reason}। "
            "क्या आप दोबारा डिलीवरी, पता अपडेट या किसी अन्य सहायता चाहते हैं?"
        ),
        "hinglish": (
            "Hello {customer_name}, Dellivery support se bol rahe hain. "
            "Aapka delivery complete nahi ho paya kyunki: {reason}. "
            "Kya aap dobara delivery, address update, ya kisi aur help chahenge?"
        ),
        "tamil": (
            "வணக்கம் {customer_name}, இது Dellivery உதவி குழு. "
            "காரணம்: {reason}. உங்கள் பார்சலை மீண்டும் டெலிவரி செய்யவா, "
            "முகவரியைப் புதுப்பிக்கவா அல்லது வேறு உதவி வேண்டுமா?"
        ),
    },
    "reattempt_proposal": {
        "english": (
            "We can arrange another delivery attempt for {date} "
            "during the {slot} slot. Would you like me to confirm it?"
        ),
        "hindi": (
            "हम {date} को {slot} समय पर दोबारा डिलीवरी कर सकते हैं। "
            "क्या मैं इसकी पुष्टि कर दूँ?"
        ),
        "hinglish": (
            "Hum {date} ko {slot} slot mein dobara delivery arrange kar sakte hain. "
            "Kya main confirm kar doon?"
        ),
        "tamil": (
            "{date} அன்று {slot} நேரத்தில் மீண்டும் டெலிவரி செய்யலாம். "
            "இதை உறுதிப்படுத்தலாமா?"
        ),
    },
    "address_proposal": {
        "english": "Would you like me to update your delivery address to: {address}?",
        "hindi": "क्या आप अपना डिलीवरी पता इस पते पर अपडेट करना चाहते हैं: {address}?",
        "hinglish": "Kya aap apna delivery address is address par update karna chahenge: {address}?",
        "tamil": "உங்கள் டெலிவரி முகவரியை இவ்வாறு புதுப்பிக்கலாமா: {address}?",
    },
    "prepaid_proposal": {
        "english": "Would you like to switch this order from Cash on Delivery to prepaid payment?",
        "hindi": "क्या आप इस ऑर्डर का भुगतान कैश ऑन डिलीवरी के बजाय ऑनलाइन करना चाहते हैं?",
        "hinglish": "Kya aap is order ka Cash on Delivery payment online prepaid mein change karna chahenge?",
        "tamil": "இந்த ஆர்டருக்கு கேஷ் ஆன் டெலிவரிக்கு பதிலாக ஆன்லைனில் பணம் செலுத்த விரும்புகிறீர்களா?",
    },
    "rto_proposal": {
        "english": "Are you sure you want to cancel the delivery and return the shipment to the seller?",
        "hindi": "क्या आप डिलीवरी रद्द करके पार्सल विक्रेता को वापस भेजना चाहते हैं?",
        "hinglish": "Kya aap delivery cancel karke parcel seller ko wapas bhejna chahte hain?",
        "tamil": "டெலிவரியை ரத்து செய்து பார்சலை விற்பனையாளருக்குத் திருப்பி அனுப்ப விரும்புகிறீர்களா?",
    },
    "human_handover": {
        "english": "Your conversation needs help from our support team. We are transferring it to a human agent.",
        "hindi": "आपकी बातचीत में हमारी सहायता टीम की मदद आवश्यक है। हम आपको एक सहायता प्रतिनिधि से जोड़ रहे हैं।",
        "hinglish": "Aapki request ke liye support team ki help chahiye. Hum aapko human support agent se connect kar rahe hain.",
        "tamil": "உங்கள் கோரிக்கைக்கு எங்கள் உதவி குழுவின் ஆதரவு தேவை. உங்களை ஒரு உதவி பிரதிநிதியுடன் இணைக்கிறோம்.",
    },
    "generic_clarification": {
        "english": "Could you please provide the missing information?",
        "hindi": "कृपया छूटी हुई जानकारी साझा करें।",
        "hinglish": "Please missing information share kar dijiye.",
        "tamil": "தயவுசெய்து விடுபட்ட தகவலை வழங்குங்கள்.",
    },
    "generic_help": {
        "english": "Could you please explain how I can help with your delivery?",
        "hindi": "कृपया बताएं कि मैं आपकी डिलीवरी में कैसे मदद कर सकता हूँ।",
        "hinglish": "Please batayein main aapki delivery mein kaise help kar sakta hoon.",
        "tamil": "உங்கள் டெலிவரிக்கு நான் எவ்வாறு உதவ வேண்டும் என்பதைத் தெரிவிக்கவும்.",
    },
}


def normalize_language(language: str | None) -> str:
    value = (language or "english").strip().lower()
    return value if value in SUPPORTED_LANGUAGES else "english"


def format_response(
    key: str,
    language: str | None = "english",
    **values: Any,
) -> str:
    selected_language = normalize_language(language)

    translations = MESSAGES.get(key)
    if translations is None:
        raise KeyError(f"Unknown response template: {key}")

    template = translations.get(
        selected_language,
        translations["english"],
    )

    return template.format(**values)


FIELD_QUESTIONS = {
    "reattempt_date": {
        "english": "Could you please provide your delivery date?",
        "hindi": "कृपया डिलीवरी की तारीख बताएं।",
        "hinglish": "Please delivery ki date bata dijiye.",
        "tamil": "டெலிவரி தேதியைத் தெரிவிக்கவும்.",
    },
    "reattempt_slot": {
        "english": "Could you please provide your delivery time slot?",
        "hindi": "कृपया डिलीवरी का समय बताएं।",
        "hinglish": "Please delivery ka time slot bata dijiye.",
        "tamil": "டெலிவரி நேரத்தைத் தெரிவிக்கவும்.",
    },
    "address_line1": {
        "english": "Could you please provide your complete delivery address?",
        "hindi": "कृपया अपना पूरा डिलीवरी पता बताएं।",
        "hinglish": "Please apna complete delivery address bata dijiye.",
        "tamil": "உங்கள் முழுமையான டெலிவரி முகவரியைத் தெரிவிக்கவும்.",
    },
    "city": {
        "english": "Could you please provide your city?",
        "hindi": "कृपया अपने शहर का नाम बताएं।",
        "hinglish": "Please apne city ka naam bata dijiye.",
        "tamil": "உங்கள் நகரத்தின் பெயரைத் தெரிவிக்கவும்.",
    },
    "pincode": {
        "english": "Could you please provide your six-digit pincode?",
        "hindi": "कृपया अपना छह अंकों का पिनकोड बताएं।",
        "hinglish": "Please apna six-digit pincode bata dijiye.",
        "tamil": "உங்கள் ஆறு இலக்க அஞ்சல் குறியீட்டைத் தெரிவிக்கவும்.",
    },
    "payment_mode": {
        "english": "Could you please confirm your payment preference?",
        "hindi": "कृपया अपनी भुगतान प्राथमिकता बताएं।",
        "hinglish": "Please apni payment preference confirm kar dijiye.",
        "tamil": "உங்கள் கட்டண விருப்பத்தை உறுதிப்படுத்தவும்.",
    },
}


def format_field_question(
    field: str,
    language: str | None = "english",
) -> str:
    selected_language = normalize_language(language)
    translations = FIELD_QUESTIONS.get(field)

    if translations is None:
        return format_response("generic_clarification", selected_language)

    return translations.get(selected_language, translations["english"])


TRANSACTION_MESSAGES = {
    "opt_out_success": {
        "english": "You have been unsubscribed from delivery notifications. We will not send you further automated messages.",
        "hindi": "आपको डिलीवरी नोटिफिकेशन से अनसब्सक्राइब कर दिया गया है। अब आपको स्वचालित संदेश नहीं भेजे जाएंगे।",
        "hinglish": "Aapko delivery notifications se unsubscribe kar diya gaya hai. Ab aapko automated messages nahi bheje jayenge.",
        "tamil": "டெலிவரி அறிவிப்புகளிலிருந்து நீங்கள் விலகியுள்ளீர்கள். இனி தானியங்கி செய்திகள் அனுப்பப்படாது.",
    },
    "opt_out_pending": {
        "english": "Your request to stop notifications has been recorded. You will not receive further automated messages. Our delivery system is still processing your request.",
        "hindi": "नोटिफिकेशन बंद करने का आपका अनुरोध दर्ज कर लिया गया है। आपको आगे स्वचालित संदेश नहीं भेजे जाएंगे। हमारी डिलीवरी प्रणाली अभी अनुरोध को संसाधित कर रही है।",
        "hinglish": "Notifications band karne ki aapki request record ho gayi hai. Aapko aur automated messages nahi bheje jayenge. Hamara delivery system abhi request process kar raha hai.",
        "tamil": "அறிவிப்புகளை நிறுத்துவதற்கான உங்கள் கோரிக்கை பதிவு செய்யப்பட்டுள்ளது. இனி தானியங்கி செய்திகள் அனுப்பப்படாது. உங்கள் கோரிக்கை இன்னும் செயல்படுத்தப்படுகிறது.",
    },
    "reattempt_missing": {
        "english": "I need your preferred delivery date and time slot before scheduling the reattempt.",
        "hindi": "दोबारा डिलीवरी शेड्यूल करने से पहले आपकी पसंदीदा तारीख और समय चाहिए।",
        "hinglish": "Dobara delivery schedule karne ke liye aapki preferred date aur time slot chahiye.",
        "tamil": "மீண்டும் டெலிவரி செய்ய உங்கள் விருப்பமான தேதி மற்றும் நேரம் தேவை.",
    },
    "reattempt_success": {
        "english": "Your delivery reattempt has been successfully scheduled for {date} during the {slot} slot. Thank you for confirming!",
        "hindi": "आपकी दोबारा डिलीवरी {date} को {slot} समय के लिए सफलतापूर्वक शेड्यूल कर दी गई है। पुष्टि करने के लिए धन्यवाद!",
        "hinglish": "Aapki dobara delivery {date} ko {slot} slot ke liye successfully schedule ho gayi hai. Confirm karne ke liye thank you!",
        "tamil": "{date} அன்று {slot} நேரத்திற்கு உங்கள் மறுடெலிவரி வெற்றிகரமாக திட்டமிடப்பட்டுள்ளது. உறுதிப்படுத்தியதற்கு நன்றி!",
    },
    "action_verification_pending": {
        "english": "I couldn't verify this request with our delivery system. I'm forwarding it to our support team for verification.",
        "hindi": "मैं आपके अनुरोध की डिलीवरी सिस्टम से पुष्टि नहीं कर पाया। इसे जाँच के लिए हमारी सहायता टीम को भेज रहा हूँ।",
        "hinglish": "Main delivery system mein aapki request verify nahi kar paya. Verification ke liye support team ko bhej raha hoon.",
        "tamil": "டெலிவரி அமைப்பில் உங்கள் கோரிக்கையை உறுதிப்படுத்த முடியவில்லை. சரிபார்ப்பதற்காக உதவி குழுவிற்கு அனுப்புகிறேன்.",
    },
}


def format_transaction_message(
    key: str,
    language: str | None = "english",
    **values: Any,
) -> str:
    selected_language = normalize_language(language)
    translations = TRANSACTION_MESSAGES.get(key)

    if translations is None:
        raise KeyError(f"Unknown transaction message: {key}")

    return translations.get(
        selected_language,
        translations["english"],
    ).format(**values)


TRANSACTION_MESSAGES.update({
    "address_missing": {
        "english": "I still need your complete address, including street, landmark, city and six-digit pincode.",
        "hindi": "मुझे आपका पूरा पता चाहिए, जिसमें सड़क, लैंडमार्क, शहर और छह अंकों का पिनकोड शामिल हो।",
        "hinglish": "Mujhe aapka complete address chahiye, including street, landmark, city aur six-digit pincode.",
        "tamil": "தெரு, அடையாள இடம், நகரம் மற்றும் ஆறு இலக்க அஞ்சல் குறியீடு உள்ளிட்ட முழுமையான முகவரி தேவை.",
    },
    "pincode_unserviceable": {
        "english": "Sorry, this pincode is not currently serviceable. Please provide another address.",
        "hindi": "क्षमा करें, इस पिनकोड पर फिलहाल डिलीवरी उपलब्ध नहीं है। कृपया दूसरा पता दें।",
        "hinglish": "Sorry, is pincode par abhi delivery available nahi hai. Please doosra address dijiye.",
        "tamil": "மன்னிக்கவும், இந்த அஞ்சல் குறியீட்டில் தற்போது டெலிவரி சேவை இல்லை. வேறு முகவரியை வழங்கவும்.",
    },
    "address_success": {
        "english": "Your delivery address has been successfully updated. Thank you for confirming.",
        "hindi": "आपका डिलीवरी पता सफलतापूर्वक अपडेट कर दिया गया है। पुष्टि करने के लिए धन्यवाद।",
        "hinglish": "Aapka delivery address successfully update ho gaya hai. Confirm karne ke liye thank you.",
        "tamil": "உங்கள் டெலிவரி முகவரி வெற்றிகரமாகப் புதுப்பிக்கப்பட்டது. உறுதிப்படுத்தியதற்கு நன்றி.",
    },
    "prepaid_pending": {
        "english": "Your request to switch to prepaid payment has been initiated. Payment is still pending; please follow the payment instructions provided by the delivery system.",
        "hindi": "प्रीपेड भुगतान में बदलने का आपका अनुरोध शुरू कर दिया गया है। भुगतान अभी बाकी है। कृपया डिलीवरी सिस्टम द्वारा दिए गए भुगतान निर्देशों का पालन करें।",
        "hinglish": "Prepaid payment mein switch karne ki request shuru ho gayi hai. Payment abhi pending hai. Please delivery system ke payment instructions follow karein.",
        "tamil": "ப்ரீபெய்ட் கட்டணத்திற்கு மாறுவதற்கான உங்கள் கோரிக்கை தொடங்கப்பட்டுள்ளது. கட்டணம் இன்னும் நிலுவையில் உள்ளது. டெலிவரி அமைப்பு வழங்கிய கட்டண வழிமுறைகளைப் பின்பற்றவும்.",
    },
    "rto_success": {
        "english": "Your return request has been successfully submitted to our delivery system.",
        "hindi": "आपका रिटर्न अनुरोध डिलीवरी सिस्टम में सफलतापूर्वक दर्ज कर दिया गया है।",
        "hinglish": "Aapki return request delivery system mein successfully submit ho gayi hai.",
        "tamil": "உங்கள் திருப்பி அனுப்பும் கோரிக்கை டெலிவரி அமைப்பில் வெற்றிகரமாகப் பதிவு செய்யப்பட்டுள்ளது.",
    },
})


TRANSACTION_MESSAGES.update({
    "safety_opt_out": {
        "english": "You have been unsubscribed from delivery notifications. We will not send you further messages. Thank you.",
        "hindi": "आपको डिलीवरी नोटिफिकेशन से अनसब्सक्राइब कर दिया गया है। अब आपको संदेश नहीं भेजे जाएंगे। धन्यवाद।",
        "hinglish": "Aapko delivery notifications se unsubscribe kar diya gaya hai. Ab aapko messages nahi bheje jayenge. Thank you.",
        "tamil": "டெலிவரி அறிவிப்புகளிலிருந்து நீங்கள் விலகியுள்ளீர்கள். இனி உங்களுக்கு செய்திகள் அனுப்பப்படாது. நன்றி.",
    },
    "safety_abuse_closed": {
        "english": "We want to help resolve your delivery issue, but we cannot continue with abusive language. This automated conversation is now closed. Please contact customer support if you need further help.",
        "hindi": "हम आपकी डिलीवरी समस्या हल करने में मदद करना चाहते हैं, लेकिन अपमानजनक भाषा के साथ बातचीत जारी नहीं रख सकते। यह स्वचालित बातचीत अब बंद कर दी गई है। आगे सहायता के लिए कृपया ग्राहक सहायता से संपर्क करें।",
        "hinglish": "Hum aapki delivery problem solve karna chahte hain, lekin abusive language ke saath conversation continue nahi kar sakte. Yeh automated conversation ab close kar di gayi hai. Further help ke liye customer support se contact karein.",
        "tamil": "உங்கள் டெலிவரி பிரச்சினையைத் தீர்க்க நாங்கள் உதவ விரும்புகிறோம். ஆனால் அவமதிக்கும் மொழியில் உரையாடலைத் தொடர முடியாது. இந்த தானியங்கி உரையாடல் மூடப்பட்டுள்ளது. மேலும் உதவிக்கு வாடிக்கையாளர் ஆதரவைத் தொடர்பு கொள்ளவும்.",
    },
    "confirmation_rejected": {
        "english": "No problem. I will not make this delivery change. Let me know if you need anything else.",
        "hindi": "कोई बात नहीं। मैं डिलीवरी में यह बदलाव नहीं करूँगा। अगर आपको और सहायता चाहिए तो बताएं।",
        "hinglish": "Koi baat nahi. Main delivery mein yeh change nahi karunga. Agar aur help chahiye toh bata dijiye.",
        "tamil": "பரவாயில்லை. இந்த டெலிவரி மாற்றத்தை நான் செய்யமாட்டேன். வேறு உதவி தேவைப்பட்டால் தெரிவிக்கவும்.",
    },
    "confirmation_accepted": {
        "english": "Thank you for confirming. I will now process your request.",
        "hindi": "पुष्टि करने के लिए धन्यवाद। अब मैं आपके अनुरोध को आगे बढ़ाऊँगा।",
        "hinglish": "Confirm karne ke liye thank you. Ab main aapki request process karunga.",
        "tamil": "உறுதிப்படுத்தியதற்கு நன்றி. இப்போது உங்கள் கோரிக்கையைச் செயல்படுத்துகிறேன்.",
    },
    "confirmation_unclear": {
        "english": "Please reply YES to confirm the proposed action or NO to cancel it.",
        "hindi": "प्रस्तावित कार्रवाई की पुष्टि करने के लिए YES या रद्द करने के लिए NO लिखें।",
        "hinglish": "Proposed action confirm karne ke liye YES ya cancel karne ke liye NO reply karein.",
        "tamil": "பரிந்துரைக்கப்பட்ட செயலை உறுதிப்படுத்த YES அல்லது ரத்து செய்ய NO என்று பதிலளிக்கவும்.",
    },
})
