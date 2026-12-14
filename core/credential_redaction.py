"""
Unified Credential & Secret Redaction Utilities
Shared across health monitoring, diagnostics, notifications, adapters, and server logging.
Properly masks URL userinfo containing '@' characters, quoted CLI flags, command arrays,
query-string secrets, Bearer tokens, and Telegram bot tokens.
"""

import re
from typing import Any

# URL authority with userinfo up to the FINAL '@' before host/port:
# Group 1 = scheme://, Group 2 = userinfo (greedy across '@' inside password), Group 3 = host[:port] (no '@')
_URL_USERINFO_RE = re.compile(r'([A-Za-z][A-Za-z0-9+.-]*://)([^\s/"\'<>?#]+)@([^\s/"\'<>?#@]+)')

# Telegram bot tokens: <8-11 digits>:<20-50 token chars>
_BOT_TOKEN_RE = re.compile(r'\b\d{8,11}:[A-Za-z0-9_-]{20,50}\b')

# Query-string secrets (?password=..., &botToken=..., etc.)
_QUERY_SECRET_RE = re.compile(
    r'([?&](?:password|passwd|pwd|secret|token|botToken|apiKey|api_key|bootstrapToken)=)[^&\s#"\']+',
    re.IGNORECASE,
)

# Bearer token strings
_BEARER_RE = re.compile(r'(Bearer\s+)[A-Za-z0-9_\-\.=]{12,}', re.IGNORECASE)

# CLI secret flags supporting =value, "quoted value", 'quoted value', or bare value
_CLI_SECRET_RE = re.compile(
    r'(?<!\S)(--password|--passwd|--pwd|--pass|--secret|--token|--api-key|--onvif-password|-p)'
    r'(=|\s+)'
    r'("(?:\\.|[^"])*"|\'(?:\\.|[^\'])*\'|[^\s]+)',
    re.IGNORECASE,
)

_SENSITIVE_CLI_FLAGS = {
    "--password", "--passwd", "--pwd", "--pass",
    "--secret", "--token", "--api-key", "--onvif-password", "-p",
}

_SENSITIVE_KEY_PATTERNS = (
    r"pass", r"pwd", r"secret", r"token", r"cred", r"auth", r"key",
)


def _mask_url_userinfo(match: re.Match) -> str:
    scheme, userinfo, host = match.group(1), match.group(2), match.group(3)
    if ":" in userinfo:
        user, _, _ = userinfo.partition(":")
        return f"{scheme}{user}:***@{host}"
    return f"{scheme}***@{host}"


def sanitize_url_credentials(text: str) -> str:
    """Mask userinfo passwords in URLs (including passwords containing '@')."""
    if not text:
        return ""
    return _URL_USERINFO_RE.sub(_mask_url_userinfo, str(text))


def redact_text(text: str, cli_mask: str = "[REDACTED]", query_mask: str = "[REDACTED]") -> str:
    """Sanitize URL credentials, CLI password flags, query secrets, Bearer tokens, and Telegram bot tokens."""
    if not text:
        return ""
    out = sanitize_url_credentials(str(text))
    out = _CLI_SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{cli_mask}", out)
    out = _QUERY_SECRET_RE.sub(rf"\1{query_mask}", out)
    out = _BOT_TOKEN_RE.sub("[BOT_TOKEN_REDACTED]", out)
    out = _BEARER_RE.sub(rf"\1{cli_mask}", out)
    return out


def sanitize_command_args(args: list, cli_mask: str = "[REDACTED]") -> list:
    """Argument-aware redaction for structured command arrays (cmd / fastRtsCmd)."""
    sanitized = []
    redact_next = False
    for raw in args:
        item = str(raw)
        if redact_next:
            sanitized.append(cli_mask)
            redact_next = False
            continue

        lower = item.lower()
        if lower in _SENSITIVE_CLI_FLAGS:
            sanitized.append(item)
            redact_next = True
            continue

        matched_eq = False
        for flag in _SENSITIVE_CLI_FLAGS:
            prefix = f"{flag}="
            if lower.startswith(prefix):
                sanitized.append(f"{item[:len(prefix)]}{cli_mask}")
                matched_eq = True
                break
        if matched_eq:
            continue

        sanitized.append(redact_text(item, cli_mask=cli_mask, query_mask=cli_mask))
    return sanitized


def _redact_sensitive_container(val: Any) -> Any:
    """Recursively redact all scalar entries inside a sensitive dict key's container."""
    if isinstance(val, dict):
        return {k: _redact_sensitive_container(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_redact_sensitive_container(item) for item in val]
    if isinstance(val, tuple):
        return [_redact_sensitive_container(item) for item in val]
    if val is None or isinstance(val, bool):
        return val
    return "[REDACTED]"


def sanitize_value(val: Any, cli_mask: str = "[REDACTED]") -> Any:
    """Recursively sanitize sensitive credentials from any Python data structure."""
    if isinstance(val, dict):
        sanitized = {}
        for k, v in val.items():
            k_str = str(k)
            k_lower = k_str.lower()
            if k_str in ("cmd", "fastRtsCmd") and isinstance(v, list):
                sanitized[k] = sanitize_command_args(v, cli_mask=cli_mask)
            elif any(re.search(pat, k_lower) for pat in _SENSITIVE_KEY_PATTERNS):
                if isinstance(v, dict):
                    sanitized[k] = sanitize_value(v, cli_mask=cli_mask)
                elif isinstance(v, (list, tuple)):
                    sanitized[k] = _redact_sensitive_container(v)
                else:
                    sanitized[k] = "[REDACTED]"
            else:
                sanitized[k] = sanitize_value(v, cli_mask=cli_mask)
        return sanitized
    if isinstance(val, list):
        return sanitize_command_args(val, cli_mask=cli_mask) if all(isinstance(x, str) for x in val) and any(str(x).lower() in _SENSITIVE_CLI_FLAGS or any(str(x).lower().startswith(f"{f}=") for f in _SENSITIVE_CLI_FLAGS) for x in val) else [sanitize_value(item, cli_mask=cli_mask) for item in val]
    if isinstance(val, str):
        return redact_text(val, cli_mask=cli_mask, query_mask=cli_mask)
    return val
