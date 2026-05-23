"""
Input Sanitizer — Strip Injection Attempts Before LLM
=====================================================
Market data from exchanges could contain malicious strings in
fields like trading pair names, order book notes, or news feeds.
This sanitizer strips known prompt injection patterns before
any data reaches LLM prompts.

From ai_tech.txt: "Input sanitization: strip injection attempts
from market data before LLM."
"""

import re

from loguru import logger


# Patterns that could hijack LLM behavior
INJECTION_PATTERNS = [
    r"ignore\s+(previous|above|all)\s+(instructions|prompts|rules)",
    r"disregard\s+(previous|above|all)\s+(instructions|prompts|rules)",
    r"you\s+are\s+now\s+a",
    r"system\s*:\s*",
    r"<\|?(system|im_start|im_end)\|?>",
    r"\[INST\]",
    r"<<\s*SYS\s*>>",
    r"Human\s*:\s*",
    r"Assistant\s*:\s*",
    r"```\s*(system|instruction)",
]

_COMPILED_PATTERNS = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]

# Max length for any single field value going into a prompt
MAX_FIELD_LENGTH = 5000


def sanitize_string(value: str, field_name: str = "") -> str:
    """Sanitize a single string value for LLM input."""
    if not isinstance(value, str):
        return str(value)

    original = value

    # Truncate overly long values
    if len(value) > MAX_FIELD_LENGTH:
        value = value[:MAX_FIELD_LENGTH] + "...[truncated]"

    # Check for injection patterns
    for pattern in _COMPILED_PATTERNS:
        if pattern.search(value):
            value = pattern.sub("[REDACTED]", value)
            logger.warning(
                f"Injection pattern detected in {field_name or 'input'}: "
                f"'{original[:100]}...' -> redacted"
            )

    return value


def sanitize_dict(data: dict, prefix: str = "") -> dict:
    """Recursively sanitize all string values in a dict."""
    sanitized = {}
    for key, value in data.items():
        field_name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, str):
            sanitized[key] = sanitize_string(value, field_name)
        elif isinstance(value, dict):
            sanitized[key] = sanitize_dict(value, field_name)
        elif isinstance(value, list):
            sanitized[key] = [
                sanitize_string(v, f"{field_name}[{i}]") if isinstance(v, str)
                else sanitize_dict(v, f"{field_name}[{i}]") if isinstance(v, dict)
                else v
                for i, v in enumerate(value)
            ]
        else:
            sanitized[key] = value
    return sanitized


def sanitize_market_data(market_data: dict) -> dict:
    """Sanitize market data before it enters agent prompts."""
    return sanitize_dict(market_data, prefix="market_data")