"""Shared identifiers for the frozen harness-outcomes scenario catalogue."""


CASE_CLASS_BY_PREFIX = {
    "CODE-": "software",
    "UI-": "ui",
    "APP-": "application",
}


def scenario_class(case_id):
    """Return the frozen scenario class for a case id, or None for unknown ids."""
    if not isinstance(case_id, str):
        return None
    return next((kind for prefix, kind in CASE_CLASS_BY_PREFIX.items()
                 if case_id.startswith(prefix)), None)
