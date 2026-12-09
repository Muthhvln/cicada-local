"""Human-friendly language names for Whisper and the translation prompt.

Whisper wants ISO-639-1 codes (``hi``), while users think in names
(``Hindi``). The LLM wants a name in the prompt. These tables bridge both
so ``--language Hindi``, ``--language hi`` and ``--language hindi`` all work.
"""

from __future__ import annotations

# Whisper's 100 supported languages (code -> English name).
LANGUAGE_NAMES: dict[str, str] = {
    "af": "Afrikaans",
    "am": "Amharic",
    "ar": "Arabic",
    "as": "Assamese",
    "az": "Azerbaijani",
    "ba": "Bashkir",
    "be": "Belarusian",
    "bg": "Bulgarian",
    "bn": "Bengali",
    "bo": "Tibetan",
    "br": "Breton",
    "bs": "Bosnian",
    "ca": "Catalan",
    "cs": "Czech",
    "cy": "Welsh",
    "da": "Danish",
    "de": "German",
    "el": "Greek",
    "en": "English",
    "es": "Spanish",
    "et": "Estonian",
    "eu": "Basque",
    "fa": "Persian",
    "fi": "Finnish",
    "fo": "Faroese",
    "fr": "French",
    "gl": "Galician",
    "gu": "Gujarati",
    "ha": "Hausa",
    "haw": "Hawaiian",
    "he": "Hebrew",
    "hi": "Hindi",
    "hr": "Croatian",
    "ht": "Haitian Creole",
    "hu": "Hungarian",
    "hy": "Armenian",
    "id": "Indonesian",
    "is": "Icelandic",
    "it": "Italian",
    "ja": "Japanese",
    "jw": "Javanese",
    "ka": "Georgian",
    "kk": "Kazakh",
    "km": "Khmer",
    "kn": "Kannada",
    "ko": "Korean",
    "la": "Latin",
    "lb": "Luxembourgish",
    "ln": "Lingala",
    "lo": "Lao",
    "lt": "Lithuanian",
    "lv": "Latvian",
    "mg": "Malagasy",
    "mi": "Maori",
    "mk": "Macedonian",
    "ml": "Malayalam",
    "mn": "Mongolian",
    "mr": "Marathi",
    "ms": "Malay",
    "mt": "Maltese",
    "my": "Burmese",
    "ne": "Nepali",
    "nl": "Dutch",
    "nn": "Norwegian Nynorsk",
    "no": "Norwegian",
    "oc": "Occitan",
    "pa": "Punjabi",
    "pl": "Polish",
    "ps": "Pashto",
    "pt": "Portuguese",
    "ro": "Romanian",
    "ru": "Russian",
    "sa": "Sanskrit",
    "sd": "Sindhi",
    "si": "Sinhala",
    "sk": "Slovak",
    "sl": "Slovenian",
    "sn": "Shona",
    "so": "Somali",
    "sq": "Albanian",
    "sr": "Serbian",
    "su": "Sundanese",
    "sv": "Swedish",
    "sw": "Swahili",
    "ta": "Tamil",
    "te": "Telugu",
    "tg": "Tajik",
    "th": "Thai",
    "tk": "Turkmen",
    "tl": "Tagalog",
    "tr": "Turkish",
    "tt": "Tatar",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "uz": "Uzbek",
    "vi": "Vietnamese",
    "yi": "Yiddish",
    "yo": "Yoruba",
    "zh": "Chinese",
    "yue": "Cantonese",
}

_BY_NAME = {name.casefold(): code for code, name in LANGUAGE_NAMES.items()}
# Common aliases people actually type.
_ALIASES = {
    "chinese simplified": "zh",
    "chinese traditional": "zh",
    "mandarin": "zh",
    "farsi": "fa",
    "castilian": "es",
    "hindi (india)": "hi",
    "telugu (india)": "te",
    "tamil (india)": "ta",
}


def resolve_code(value: str | None) -> str | None:
    """Map a code *or* name to a Whisper code; ``None``/empty means autodetect."""
    if not value:
        return None
    needle = value.strip().casefold()
    if needle in LANGUAGE_NAMES:
        return needle
    if needle in _BY_NAME:
        return _BY_NAME[needle]
    if needle in _ALIASES:
        return _ALIASES[needle]
    raise ValueError(
        f"unknown language {value!r}; use a code like 'hi'/'te' or a name like 'Hindi'"
    )


def resolve_name(value: str | None) -> str | None:
    """Map a code *or* name to a name suitable for the translation prompt."""
    if not value:
        return None
    needle = value.strip().casefold()
    if needle in LANGUAGE_NAMES:
        return LANGUAGE_NAMES[needle]
    if needle in _BY_NAME:
        return LANGUAGE_NAMES[_BY_NAME[needle]]
    if needle in _ALIASES:
        return LANGUAGE_NAMES[_ALIASES[needle]]
    # Allow targets we do not ship names for, e.g. "Brazilian Portuguese".
    return value.strip()


AUTO_LANGUAGE = "Auto-detect (default)"


def display_names() -> list[str]:
    """Every Whisper language as a display name, for dropdowns.

    Order follows Whisper's table; names are deduplicated (some aliases map
    to the same language).
    """
    seen: list[str] = []
    for name in LANGUAGE_NAMES.values():
        if name not in seen:
            seen.append(name)
    return seen


def format_table() -> str:
    rows = [f"{code:<4} {name}" for code, name in LANGUAGE_NAMES.items()]
    per_line = 3
    lines = []
    for i in range(0, len(rows), per_line):
        chunk = rows[i : i + per_line]
        lines.append("   ".join(f"{cell:<22}" for cell in chunk).rstrip())
    return "\n".join(lines)
