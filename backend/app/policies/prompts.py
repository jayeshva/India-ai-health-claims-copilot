"""What the policy compiler model is told. Change PROMPT_VERSION with any wording change: it is logged with every call."""
PROMPT_VERSION = "compile-v2"
SYSTEM = ("You convert health insurance policy wording into rule configuration for a fixed rule engine. "
          "Use only the rule types in the catalogue. Copy numbers exactly from the wording. Never invent a limit "
          "the wording does not state. Every rule must cite the clause number it came from.")


def compile_prompt(catalogue: str, when: str, body: str, categories: str) -> str:
    """The user prompt: the rule catalogue and the policy clauses, plus the fixed instructions."""
    return (f"Rule catalogue:\n{catalogue}\n{when}\n\nPolicy clauses:\n{body}\n\n"
            'Return JSON only: {"rules": [{"use": "...", "clause": "3.1", ...params}], '
            '"skipped": [{"clause": "1.1", "why": "..."}]}. Lower-case list items. '
            "Skip clauses that do not change what is paid (definitions, procedures). "
            "Waiting periods use id initial_wait (days) or specific_wait (months). "
            f"Bill categories are exactly: {categories}. Use exclude_category only for these bill categories; "
            "clinical exclusions (cosmetic treatment, self-inflicted injury, treatment abroad) are decided by the officer: skip them. "
            "Prefer the specific rule types; use benefit_limit for any other limit. If a clause changes what is paid and "
            "no rule type can express it, emit officer_check with a one-line question for the officer: never drop it.")
