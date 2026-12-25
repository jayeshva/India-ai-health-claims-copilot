"""Bill line -> category. A dictionary handles the known vocabulary; only lines it
cannot place go to the LLM, which must answer from the fixed category list."""
from __future__ import annotations

import re

NON_PAYABLE_ITEMS = [
    "admission kit", "toiletries", "toiletry", "attendant", "documentation", "gloves",
    "diet charges for attendant", "attendant diet", "telephone", "cosmetic",
    "registration", "file charges", "medical records",
]

PATTERNS: list[tuple[str, str]] = [
    (r"\bicu\b|intensive care|iccu|nicu|critical care", "icu"),
    (r"room( rent| charges)?|bed charges|ward charges|accommodation", "room_rent"),
    (r"nursing", "nursing"),
    (r"anaesth|anesth", "anaesthetist"),
    (r"surgeon|surgery fee|operating fee|professional fee.*surg", "surgeon"),
    (r"\bot\b|operation theatre|operating theatre|theatre charges", "ot"),
    (r"doctor|consultation|physician|visit", "doctor_visit"),
    (r"pharmacy|medicine|drug", "pharmacy"),
    (r"implant|stent|lens|iol|prosthe", "implants"),
    (r"consumable|disposable|surgical items", "consumables"),
    (r"diagnostic|lab|investigation|x-?ray|scan|mri|ct\b|ultrasound|ecg|pathology|radiology|blood test", "diagnostics"),
    (r"procedure|package|phaco|cataract surgery", "procedure"),
]


def categorise(description: str) -> tuple[str | None, str | None]:
    """Returns (category, non_payable_item). category None = unknown, ask the LLM."""
    d = description.lower().strip()
    for item in NON_PAYABLE_ITEMS:
        if item in d:
            return "non_payable", item
    for pat, cat in PATTERNS:
        if re.search(pat, d):
            return cat, None
    return None, None


CONDITION_WORDS = {
    "cataract": ["cataract", "phaco", "iol"],
    "inguinal hernia": ["inguinal hernia"],
    "hernia": ["hernia"],
    "knee replacement": ["knee replacement", "tkr", "arthroplasty of knee"],
    "hysterectomy": ["hysterectomy"],
    "kidney stone": ["kidney stone", "renal calculus", "nephrolithiasis", "ureteric calculus", "urolithiasis"],
}
ACCIDENT_WORDS = ["fracture", "accident", "injury", "trauma", "rta", "fall", "burn", "laceration"]


def conditions_for(*texts: str | None) -> list[str]:
    hay = " ".join(t.lower() for t in texts if t)
    return [c for c, words in CONDITION_WORDS.items() if any(w in hay for w in words)]


def looks_accidental(*texts: str | None) -> bool:
    hay = " ".join(t.lower() for t in texts if t)
    return any(re.search(rf"\b{w}", hay) for w in ACCIDENT_WORDS)
