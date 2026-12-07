from typing import Any

_FORMULA_PREFIXES = ("=", "+", "-", "@")


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection by prefixing leading =, +, -, or @ with a single quote."""
    if value is None:
        return ""
    if isinstance(value, str):
        stripped = value.lstrip()
        if value.startswith(_FORMULA_PREFIXES) or stripped.startswith(_FORMULA_PREFIXES):
            return f"'{value}"
    return value
