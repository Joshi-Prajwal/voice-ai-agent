"""Recognize immediate hazards and clear requests to stop calling."""

import re
from unicodedata import normalize


# Keep Hindi vowel marks inside a word while treating danda as punctuation.
_WORD = r"\w\u0900-\u0963\u0966-\u097f"


def _whole_word(pattern: str) -> re.Pattern:
    return re.compile(rf"(?<![{_WORD}])(?:{pattern})(?![{_WORD}])")


_GAS = _whole_word(
    r"gas\s+(?:(?:stove|cooker|cylinder)\s+(?:(?:is|was)\s+)?)?(?:smell|leak(?:ing)?)|"
    r"gas(?!\s+(?:stove|cooker|cylinder|pressure|burner)\b)|"
    r"गैस(?!\s+(?:चूल्हा|चूल्हे|स्टोव|सिलेंडर))|"
    r"गैस(?:\s+(?:चूल्हा|चूल्हे|स्टोव|सिलेंडर))?\s+(?:लीक|की\s+(?:गंध|बदबू))"
)
_DANGER = _whole_word(
    r"burning|smoke|smoking|(?:caught|on)\s+fire|spark(?:s|ing)?(?!\s+plugs?\b)|shocks?(?!\s+absorbers?\b)|"
    r"jalne(?:\s+ki\s+badb(?:u|oo))?|dhua+n?|chingaa?ri|jhatka|"
    r"जलने|जल\s+रह[ाीे]|आग\s+लग(?:ी|ने)?|धुआं|धुआँ|धुँआ|धुआ|चिंगारी|करंट|झटका"
)
_DO_NOT_CALL = _whole_word(
    r"(?:do\s+not|don't|never)\s+(?:call|phone)(?:\s+me)?\s+(?:again|anymore|ever)|"
    r"(?:do\s+not|don't|never)\s+(?:call|phone)(?:\s+me)?(?=\s*(?:[.!?,।]|$))|"
    r"stop\s+calling(?:\s+me)?|no\s+more\s+calls|"
    r"(?:dobara|dobaara|phir|aage\s+se)\s+(?:mujhe\s+)?(?:call|phone|fon)\s+mat\s+(?:karna|karo|kijiye)|"
    r"(?:call|phone|fon)\s+mat\s+(?:karna|karo|kijiye)\s+(?:dobara|dobaara|phir)|"
    r"(?:दोबारा|दुबारा|फिर|आगे\s+से)\s+(?:मुझे\s+)?(?:कॉल|फोन|फ़ोन)\s+मत\s+(?:करना|करो|कीजिए|करिए)|"
    r"(?:कॉल|फोन|फ़ोन)\s+मत\s+(?:करना|करो|कीजिए|करिए)\s+(?:दोबारा|दुबारा|फिर)"
)


def _clean(text: str) -> str:
    return normalize("NFKC", text).casefold().replace("’", "'")


def detect_danger(text: str) -> str | None:
    text = _clean(text)
    if _GAS.search(text):
        return "gas"
    if _DANGER.search(text):
        return "appliance"
    return None


def requests_no_more_calls(text: str) -> bool:
    return bool(_DO_NOT_CALL.search(_clean(text)))
