"""Customer messages for the calling flow."""

_MESSAGES = {
    "menu": (
        "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
        "कल की विज़िट की पुष्टि के लिए 1 दबाएँ, रद्द करने के लिए 2 और समय बदलने के लिए 3 दबाएँ।",
    ),
    "wrong_key": ("That key isn't one of the options.", "आपने दिए गए विकल्पों में से कोई बटन नहीं दबाया।"),
    "no_answer": ("We didn't get a response.", "हमें आपका जवाब नहीं मिला।"),
    "confirm_details": (
        "Thanks, a few quick questions. What is the problem?",
        "धन्यवाद। कुछ छोटे सवाल हैं। क्या समस्या है?",
    ),
    "reschedule_details": (
        "What day and time would work for your visit?",
        "विज़िट के लिए कौन-सा दिन और समय आपके लिए ठीक रहेगा?",
    ),
    "cancelled": ("Your visit has been cancelled.", "आपकी विज़िट रद्द कर दी गई है।"),
    "handoff": ("Our team will review your visit.", "हमारी टीम आपकी विज़िट की समीक्षा करेगी।"),
    "confirmed": ("Your visit is confirmed.", "आपकी विज़िट की पुष्टि हो गई है।"),
    "rescheduled": ("Your visit has been moved to {slot_id}.", "आपकी विज़िट का समय बदलकर {slot_id} कर दिया गया है।"),
}


def customer_message(name: str, language: str, **values: str) -> str:
    english, hindi = _MESSAGES[name]
    return (hindi if language in ("hi", "hinglish") else english).format(**values)
