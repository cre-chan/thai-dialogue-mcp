"""Provider metadata is available without importing any speech libraries."""

from typing import Literal

Provider = Literal["wayu", "vachana", "gemini"]
GEMINI_MODEL = "gemini-3.8-flash-tts"
WAYU_MODEL = "wayu-ai/wayu-paxa-tts-edge"
WAYU_REVISION = "8196688df56a8d08ccfa186505343adff412ab6b"
VACHANA_MODEL = "VIZINTZOR/VachanaTTS"
VACHANA_REVISION = "6fa5f03a26f8ec0c0e0582e9e6812efa84d38688"

CATALOG = {
    "wayu": {
        "model": WAYU_MODEL,
        "license": "CC-BY-NC-4.0",
        "local": True,
        "module": "wayu_tts",
        "defaults": ["f_young_clear", "m_young_clear"],
        "voices": [
            "f_teen_bright",
            "f_young_bright",
            "f_young_clear",
            "f_young_warm",
            "f_mid_clear",
            "f_mid_warm",
            "f_elderly_soft",
            "f_elderly_low",
            "m_teen_bright",
            "m_young_clear",
            "m_mid_warm",
            "m_elderly_deep",
        ],
    },
    "vachana": {
        "model": VACHANA_MODEL,
        "license": "MIT (model card)",
        "local": True,
        "module": "vachanatts",
        "defaults": ["th_f_1", "th_m_1"],
        "voices": ["th_f_1", "th_f_2", "th_m_1", "th_m_2"],
    },
    "gemini": {
        "model": GEMINI_MODEL,
        "license": "Google Gemini API terms",
        "local": False,
        "module": "google.genai",
        "defaults": ["Fola", "Charon"],
        # Other prebuilt names are validated by the API, whose voice library can change.
        "voices": ["Fola", "Charon", "Kore", "Puck", "Aoede", "Zephyr", "Fenrir"],
    },
}


def resolve_voices(provider: Provider, a: str | None, b: str | None) -> dict[str, str]:
    entry = CATALOG[provider]
    voices = {"A": a or entry["defaults"][0], "B": b or entry["defaults"][1]}
    if provider != "gemini":
        for voice in voices.values():
            if voice not in entry["voices"]:
                raise ValueError(f"Unknown {provider} voice: {voice}. Use list_tts_providers.")
    return voices
