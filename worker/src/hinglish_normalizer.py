"""Hindi, English, and code-switched Hinglish text normalizer for TTS."""

from __future__ import annotations

import re
from dataclasses import dataclass

from indic_transliteration import sanscript

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_TOKEN_RE = re.compile(r"([\u0900-\u097FA-Za-z0-9']+|[^\u0900-\u097FA-Za-z0-9']+)")

# Unambiguous conversational Roman Hindi words (do NOT collide with common English words).
_STRICT_ROMAN_HINDI: dict[str, str] = {
    "namaste": "नमस्ते",
    "namaskar": "नमस्कार",
    "pranam": "प्रणाम",
    "arre": "अरे",
    "bhai": "भाई",
    "bhaiya": "भैया",
    "yaar": "यार",
    "dost": "दोस्त",
    "dosto": "दोस्तो",
    "doston": "दोस्तों",
    "mitron": "मित्रों",
    "aaj": "आज",
    "kal": "कल",
    "parso": "परसों",
    "abhi": "अभी",
    "jaldi": "जल्दी",
    "subah": "सुबह",
    "shaam": "शाम",
    "raat": "रात",
    "samay": "समय",
    "waqt": "वक़्त",
    "baje": "बजे",
    "ek": "एक",
    "teen": "तीन",
    "chaar": "चार",
    "paanch": "पाँच",
    "chhe": "छह",
    "saat": "सात",
    "aath": "आठ",
    "nau": "नौ",
    "das": "दस",
    "mai": "मैं",
    "tum": "तुम",
    "aap": "आप",
    "yeh": "यह",
    "woh": "वह",
    "mera": "मेरा",
    "meri": "मेरी",
    "mere": "मेरे",
    "tera": "तेरा",
    "teri": "तेरी",
    "tere": "तेरे",
    "hamara": "हमारा",
    "hamari": "हमारी",
    "hamare": "हमारे",
    "aapka": "आपका",
    "aapki": "आपकी",
    "aapke": "आपके",
    "apna": "अपना",
    "apni": "अपनी",
    "apne": "अपने",
    "uska": "उसका",
    "uski": "उसकी",
    "uske": "उसके",
    "iska": "इसका",
    "iski": "इसकी",
    "iske": "इसके",
    "ka": "का",
    "ki": "की",
    "ke": "के",
    "ko": "को",
    "mein": "में",
    "pe": "पे",
    "tak": "तक",
    "liye": "लिए",
    "saath": "साथ",
    "paas": "पास",
    "baad": "बाद",
    "pehle": "पहले",
    "andar": "अंदर",
    "bahar": "बाहर",
    "upar": "ऊपर",
    "niche": "नीचे",
    "aur": "और",
    "ya": "या",
    "lekin": "लेकिन",
    "magar": "मगर",
    "parantu": "परंतु",
    "kyunki": "क्योंकि",
    "kyuki": "क्योंकि",
    "agar": "अगर",
    "toh": "तो",
    "bhi": "भी",
    "sirf": "सिर्फ़",
    "kya": "क्या",
    "kyun": "क्यों",
    "kyu": "क्यूँ",
    "kaise": "कैसे",
    "kaisa": "कैसा",
    "kaisi": "कैसी",
    "kab": "कब",
    "kahan": "कहाँ",
    "kaha": "कहा",
    "kaun": "कौन",
    "kitna": "कितना",
    "kitni": "कितनी",
    "kitne": "कितने",
    "hai": "है",
    "hain": "हैं",
    "hun": "हूँ",
    "hoon": "हूँ",
    "tha": "था",
    "thi": "थी",
    "hoga": "होगा",
    "hogi": "होगी",
    "honge": "होंगे",
    "gaya": "गया",
    "gayi": "गई",
    "gaye": "गए",
    "raha": "रहा",
    "rahi": "रही",
    "rahe": "रहे",
    "kar": "कर",
    "karo": "करो",
    "karna": "करना",
    "karni": "करनी",
    "karne": "करने",
    "kiya": "किया",
    "karke": "करके",
    "karta": "करता",
    "karti": "करती",
    "karte": "करते",
    "dekh": "देख",
    "dekho": "देखो",
    "dekhna": "देखना",
    "dekha": "देखा",
    "suno": "सुनो",
    "sunna": "सुनना",
    "suna": "सुना",
    "bolo": "बोलो",
    "bolna": "बोलना",
    "bola": "बोला",
    "chal": "चल",
    "chalo": "चलो",
    "chalna": "चलना",
    "aao": "आओ",
    "aana": "आना",
    "aaya": "आया",
    "aayi": "आई",
    "jao": "जाओ",
    "jana": "जाना",
    "jaana": "जाना",
    "bata": "बता",
    "batao": "बताओ",
    "batana": "बताना",
    "bataya": "बताया",
    "samajh": "समझ",
    "samjho": "समझो",
    "samjha": "समझा",
    "mil": "मिल",
    "milo": "मिलो",
    "milna": "मिलना",
    "mila": "मिला",
    "bhej": "भेज",
    "bhejo": "भेजो",
    "bhejna": "भेजना",
    "bheja": "भेजा",
    "rakh": "रख",
    "rakho": "रखो",
    "rakhna": "रखना",
    "rakha": "रखा",
    "ruk": "रुक",
    "ruko": "रुको",
    "lena": "लेना",
    "dena": "देना",
    "nahi": "नहीं",
    "nahin": "नहीं",
    "haan": "हाँ",
    "ji": "जी",
    "bilkul": "बिल्कुल",
    "zaroor": "ज़रूर",
    "zaroori": "ज़रूरी",
    "kripya": "कृपया",
    "dhanyawad": "धन्यवाद",
    "shukriya": "शुक्रिया",
    "accha": "अच्छा",
    "acha": "अच्छा",
    "achha": "अच्छा",
    "theek": "ठीक",
    "thik": "ठीक",
    "bura": "बुरा",
    "sahi": "सही",
    "galat": "ग़लत",
    "thoda": "थोड़ा",
    "thodi": "थोड़ी",
    "thode": "थोड़े",
    "bahut": "बहुत",
    "zyada": "ज़्यादा",
    "jyada": "ज़्यादा",
    "kam": "कम",
    "sabhi": "सभी",
    "kuch": "कुछ",
    "koi": "कोई",
    "naya": "नया",
    "nayi": "नई",
    "naye": "नये",
    "purana": "पुराना",
    "bada": "बड़ा",
    "badi": "बड़ी",
    "chhota": "छोटा",
    "chhoti": "छोटी",
    "khush": "खुश",
    "dukhi": "दुखी",
    "gussa": "गुस्सा",
    "pyaar": "प्यार",
    "kaam": "काम",
    "ghar": "घर",
    "baat": "बात",
    "waala": "वाला",
    "wala": "वाला",
    "wali": "वाली",
    "wale": "वाले",
    "khaas": "ख़ास",
    "khabar": "ख़बर",
    "awaaz": "आवाज़",
    "awaz": "आवाज़",
    "bhasha": "भाषा",
    "shabd": "शब्द",
    "duniya": "दुनिया",
    "logon": "लोगों",
    "bacha": "बच्चा",
    "bachcha": "बच्चा",
    "bacche": "बच्चे",
    "ladka": "लड़का",
    "ladki": "लड़की",
    "aadmi": "आदमी",
    "aurat": "औरत",
    "paani": "पानी",
    "khana": "खाना",
    "chai": "चाय",
    "phir": "फिर",
    "fir": "फिर",
    "jab": "जब",
    "tab": "तब",
    "yahan": "यहाँ",
    "wahan": "वहाँ",
    "idhar": "इधर",
    "udhar": "उधर",
    "pata": "पता",
    "laga": "लगा",
    "lagta": "लगता",
    "chahiye": "चाहिए",
    "sakta": "सकता",
    "sakti": "सकती",
    "sakte": "सकते",
    "paayega": "पाएगा",
    "padega": "पड़ेगा",
    "dega": "देगा",
    "lega": "लेगा",
    "karega": "करेगा",
    "karegi": "करेगी",
    "karenge": "करेंगे",
    "jaan": "जान",
    "jaankari": "जानकारी",
    "zindagi": "ज़िंदगी",
    "kismat": "क़िस्मत",
    "mushkil": "मुश्किल",
    "aasaan": "आसान",
    "taiyar": "तैयार",
    "shuru": "शुरू",
    "khatam": "ख़त्म",
}

# Words valid in BOTH English and Roman Hindi; resolved via surrounding sentence context.
_OVERLAP_HINDI_EN: dict[str, str] = {
    "to": "तो",
    "me": "में",
    "are": "अरे",
    "hi": "ही",
    "do": "दो",
    "ho": "हो",
    "se": "से",
    "ne": "ने",
    "par": "पर",
    "the": "थे",
    "main": "मैं",
    "hum": "हम",
    "log": "लोग",
    "tu": "तू",
    "ye": "ये",
    "wo": "वो",
    "na": "ना",
    "ha": "हाँ",
    "mat": "मत",
    "de": "दे",
    "le": "ले",
    "lo": "लो",
    "sun": "सुन",
    "bol": "बोल",
    "bas": "बस",
    "sab": "सब",
    "har": "हर",
    "din": "दिन",
    "der": "देर",
    "lag": "लग",
}

_COMMON_ENGLISH: set[str] = {
    "a", "an", "and", "are", "as", "at", "audio", "be", "but", "by", "call", "can", "check", "come",
    "crisp", "data", "day", "deadline", "delivery", "do", "does", "done", "don't", "download", "email", "end", "english", "evening", "every", "everyone",
    "fast", "file", "files", "final", "five", "folder", "for", "four", "from", "get", "go", "good", "great", "guy", "guys",
    "had", "has", "have", "hello", "help", "her", "here", "hey", "hi", "him", "his", "how",
    "i", "if", "in", "into", "is", "it", "its", "just", "keep", "know", "late", "let", "like",
    "link", "live", "look", "mail", "main", "make", "man", "many", "may", "me", "meeting", "mic", "minute",
    "minutes", "mode", "more", "most", "much", "music", "my", "name", "need", "new", "next",
    "nice", "night", "no", "not", "now", "of", "off", "office", "ok", "okay", "on", "one", "only", "or",
    "other", "our", "out", "over", "part", "people", "phone", "play", "please", "podcast",
    "present", "problem", "project", "quick", "really", "record", "recorded", "recording", "report", "right", "room",
    "run", "same", "say", "see", "send", "server", "session", "share", "she", "should", "show",
    "six", "so", "some", "sorry", "sound", "sounds", "speak", "speaker", "speed", "start",
    "still", "stop", "studio", "super", "sure", "system", "take", "talk", "team", "test", "text",
    "thank", "thanks", "that", "the", "their", "them", "then", "there", "these", "they", "thing",
    "think", "this", "those", "three", "time", "to", "today", "tomorrow", "tone", "too", "try",
    "two", "up", "update", "us", "use", "user", "very", "video", "voice", "wait", "want", "was",
    "watch", "way", "we", "week", "welcome", "well", "were", "what", "when", "where", "which",
    "while", "who", "why", "will", "with", "work", "world", "would", "write", "yes", "you",
    "your", "youtube", "zero",
}

_ENGLISH_SUFFIX_RE = re.compile(
    r"(?:tion|sion|ment|ness|able|ible|ance|ence|ship|ward|ing|ed|ly|ful|less|ous|ive|ize|ise)$",
    re.IGNORECASE,
)
_ENGLISH_CLUSTER_RE = re.compile(r"^(?:cr|str|spr|spl|scr|shr|thr|tr|dr|br|fr|gr|pr|pl|cl|fl|gl|sl|sp|st|sw|sm|sn|sk|tw|wr|kn)")


@dataclass(frozen=True)
class TextSegment:
    text: str
    language_id: str  # "hi" | "en"


@dataclass(frozen=True)
class NormalizedTextResult:
    original_text: str
    normalized_text: str
    detected_mode: str  # "hi" | "en" | "hinglish"
    segments: list[TextSegment]


def _is_strong_english(token: str) -> bool:
    low = token.lower()
    if low in _STRICT_ROMAN_HINDI:
        return False
    if low in _COMMON_ENGLISH and low not in _OVERLAP_HINDI_EN:
        return True
    if "'" in token or (token.isupper() and len(token) >= 2):
        return True
    if _ENGLISH_SUFFIX_RE.search(low) and len(low) >= 5:
        return True
    if _ENGLISH_CLUSTER_RE.match(low) and not low.endswith(("aa", "ii", "oo", "ega", "ogi", "enge", "na")):
        return True
    if any(pat in low for pat in ("qu", "wh", "ck", "ight", "ough", "x", "z")) and low not in {"khabar", "waqt"}:
        if not low.endswith(("aa", "ii", "oo", "ega", "ogi", "enge", "na")):
            return True
    return False


def _roman_hindi_to_devanagari(word: str) -> str:
    low = word.lower()
    if low in _STRICT_ROMAN_HINDI:
        return _STRICT_ROMAN_HINDI[low]
    if low in _OVERLAP_HINDI_EN:
        return _OVERLAP_HINDI_EN[low]

    itrans = low.replace("ee", "I").replace("oo", "U").replace("aa", "A")
    dev = sanscript.transliterate(itrans, sanscript.ITRANS, sanscript.DEVANAGARI)
    if dev.endswith("्"):
        dev = dev[:-1]
    return dev


class HinglishNormalizer:
    """Converts mixed Devanagari / Romanized Hindi / English text into clean TTS spans."""

    def normalize(self, text: str, force_mode: str | None = None) -> NormalizedTextResult:
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            return NormalizedTextResult(
                original_text=text,
                normalized_text="",
                detected_mode="en",
                segments=[],
            )

        raw_tokens = _TOKEN_RE.findall(cleaned)
        prelim: list[tuple[str, str | None]] = []

        for tok in raw_tokens:
            if not re.match(r"^[\u0900-\u097FA-Za-z0-9']+$", tok):
                prelim.append((tok, None))
                continue
            low = tok.lower()
            if _DEVANAGARI_RE.search(tok):
                prelim.append((tok, "hi_dev"))
            elif tok.isdigit():
                prelim.append((tok, None))
            elif force_mode == "en":
                prelim.append((tok, "en"))
            elif low in _STRICT_ROMAN_HINDI:
                prelim.append((tok, "hi_rom"))
            elif _is_strong_english(tok):
                prelim.append((tok, "en"))
            elif low in _OVERLAP_HINDI_EN:
                prelim.append((tok, "overlap"))
            else:
                prelim.append((tok, "ambig"))

        has_strict_hindi = any(t in ("hi_dev", "hi_rom") for _, t in prelim) or force_mode == "hi"

        # Resolve overlap and ambiguous tokens iteratively so "the"/"and" propagate across adjacent English phrases.
        word_indices = [i for i, (_, tag) in enumerate(prelim) if tag is not None]
        resolved: list[tuple[str, str | None]] = list(prelim)

        for pos, idx in enumerate(word_indices):
            tok, tag = resolved[idx]
            if tag != "overlap":
                continue

            prev_tag = resolved[word_indices[pos - 1]][1] if pos > 0 else None
            next_tag = resolved[word_indices[pos + 1]][1] if pos + 1 < len(word_indices) else None

            if not has_strict_hindi:
                resolved[idx] = (tok, "en")
            else:
                adj_en = prev_tag == "en" or next_tag == "en"
                adj_hi = prev_tag in ("hi_dev", "hi_rom") or next_tag in ("hi_dev", "hi_rom")
                if adj_en and not adj_hi:
                    resolved[idx] = (tok, "en")
                elif tok.lower() in _COMMON_ENGLISH and not adj_hi:
                    resolved[idx] = (tok, "en")
                else:
                    resolved[idx] = (tok, "hi_rom")

        for _ in range(2):
            for pos, idx in enumerate(word_indices):
                tok, tag = resolved[idx]
                if tag != "ambig":
                    continue
                if not has_strict_hindi:
                    resolved[idx] = (tok, "en")
                    continue
                prev_tag = resolved[word_indices[pos - 1]][1] if pos > 0 else None
                next_tag = resolved[word_indices[pos + 1]][1] if pos + 1 < len(word_indices) else None
                if (prev_tag == "en" or next_tag == "en") and not (prev_tag in ("hi_dev", "hi_rom") and next_tag in ("hi_dev", "hi_rom")):
                    resolved[idx] = (tok, "en")

        for pos, idx in enumerate(word_indices):
            tok, tag = resolved[idx]
            if tag == "ambig":
                resolved[idx] = (tok, "hi_rom")

        has_hi = False
        has_en = False
        final_tokens: list[tuple[str, str | None]] = []
        for tok, tag in resolved:
            if tag == "hi_dev":
                has_hi = True
                final_tokens.append((tok, "hi"))
            elif tag == "hi_rom":
                has_hi = True
                final_tokens.append((_roman_hindi_to_devanagari(tok), "hi"))
            elif tag == "en":
                has_en = True
                final_tokens.append((tok, "en"))
            else:
                final_tokens.append((tok, None))

        segments: list[TextSegment] = []
        cur_lang: str | None = None
        cur_parts: list[str] = []
        for tok, lang in final_tokens:
            if lang is not None and cur_lang is not None and lang != cur_lang:
                seg_text = "".join(cur_parts).strip()
                if seg_text:
                    segments.append(TextSegment(text=seg_text, language_id=cur_lang))
                cur_parts = [tok]
                cur_lang = lang
            else:
                if lang is not None and cur_lang is None:
                    cur_lang = lang
                cur_parts.append(tok)

        if cur_parts:
            seg_text = "".join(cur_parts).strip()
            if seg_text:
                segments.append(TextSegment(text=seg_text, language_id=cur_lang or "en"))

        normalized_text = "".join(tok for tok, _ in final_tokens)

        if has_hi and has_en:
            detected_mode = "hinglish"
        elif has_hi:
            detected_mode = "hi"
        else:
            detected_mode = "en"

        return NormalizedTextResult(
            original_text=text,
            normalized_text=normalized_text,
            detected_mode=detected_mode,
            segments=segments,
        )
