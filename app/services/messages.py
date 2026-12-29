"""Customer messages and transcript turns for the calling flow."""

from datetime import UTC, datetime
from typing import Literal

from app.schemas import TranscriptTurn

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
    "problem": ("What is the problem with the appliance?", "उपकरण में क्या समस्या है?"),
    "landmark": ("What is a nearby landmark?", "आपके पते के पास कौन-सी पहचान वाली जगह है?"),
    "confirm_time": (
        "Your visit is booked for {slot_id}. Does that time suit you?",
        "आपकी विज़िट {slot_id} के लिए बुक है। क्या यह समय आपको ठीक है?",
    ),
    "new_time": ("What day or time works for you instead?", "इसके बजाय कौन-सा दिन या समय ठीक रहेगा?"),
    "not_available": (
        "I understand that the booked time does not work for you. What day or time works instead?",
        "समझ गया, बुक किया हुआ समय आपको ठीक नहीं है। इसके बजाय कौन-सा दिन या समय ठीक रहेगा?",
    ),
    "simple_problem": ("What isn't working?", "क्या काम नहीं कर रहा है?"),
    "simple_landmark": ("What place is near your home?", "आपके घर के पास कौन-सी जगह है?"),
    "simple_time": ("What time can you be home?", "आप किस समय घर पर रहेंगे?"),
    "offer_slots": ("Would {choices} suit you?", "क्या {choices} में से कोई समय आपको ठीक है?"),
    "full_slot": (
        "{slot_id} is full. Would {choices} suit you?",
        "{slot_id} का समय भर गया है। क्या {choices} में से कोई समय आपको ठीक है?",
    ),
    "full_slot_review": ("{slot_id} is full. Our team will review the booking.",
                         "{slot_id} का समय भर गया है। हमारी टीम बुकिंग की समीक्षा करेगी।"),
    "no_slots": ("There are no other open slots for that day.", "उस दिन कोई दूसरा समय खाली नहीं है।"),
    "no_matching_slots": (
        "There are no open slots in that part of the day. Could you choose another time or day?",
        "दिन के उस हिस्से में कोई समय खाली नहीं है। क्या आप कोई दूसरा समय या दिन बता सकते हैं?",
    ),
    "invalid_date": (
        "We can schedule a visit from tomorrow onward. What day works for you?",
        "हम कल से आगे की विज़िट बुक कर सकते हैं। कौन-सा दिन आपको ठीक रहेगा?",
    ),
    "danger": (
        "Stop using the appliance. Switch it off and unplug it only if it is safe to do so. Our team will review this urgently.",
        "उपकरण का इस्तेमाल बंद करें। अगर सुरक्षित हो, तभी उसे बंद करें और प्लग निकालें। हमारी टीम इस पर तुरंत ध्यान देगी।",
    ),
    "gas_danger": (
        "Stop using the appliance. If you suspect a gas leak, do not touch switches or plugs. Move away and call your gas emergency service from a safe place.",
        "उपकरण का इस्तेमाल बंद करें। गैस लीक का शक हो तो स्विच या प्लग न छुएँ। सुरक्षित जगह जाकर गैस आपातकालीन सेवा को कॉल करें।",
    ),
    "do_not_call": (
        "Sorry for the inconvenience. We will not call you again.",
        "असुविधा के लिए माफ़ कीजिए। हम आपको दोबारा कॉल नहीं करेंगे।",
    ),
    "confirmed_slot": ("Your visit is confirmed for {slot_id}.", "आपकी विज़िट {slot_id} के लिए पक्की है।"),
    "requested_date": (
        "I have recorded {date} as your requested date and released the old slot.",
        "मैंने {date} आपकी पसंद की तारीख के रूप में दर्ज कर ली है और पुराना समय खाली कर दिया है।",
    ),
}


def customer_message(name: str, language: str, **values: str) -> str:
    english, hindi = _MESSAGES[name]
    return (hindi if language in ("hi", "hinglish") else english).format(**values)


def slot_choices(slots: list[str], language: str) -> str:
    if len(slots) < 2:
        return "".join(slots)
    last = " या " if language in ("hi", "hinglish") else " or "
    return ", ".join(slots[:-1]) + last + slots[-1]


def transcript_turn(speaker: Literal["customer", "agent"], text: str) -> dict:
    return TranscriptTurn(speaker=speaker, text=text, time=datetime.now(UTC).isoformat()).model_dump()
