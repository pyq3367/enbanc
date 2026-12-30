"""Classify a failed call so the ledger says *why*, not just that it failed.

A run that failed five ways at once is unreadable if every path records the same
word. Naming the kind is what lets a retry be automatic where it can help and
immediate where it cannot: a rate limit deserves another try, a malformed
request does not.

The classification is deliberately string based. Providers are third party — a
CLI, an HTTP endpoint, an internal gateway — and none of them agree on an error
object, so the only portable evidence is the message text.
"""

from __future__ import annotations

import re

#: Retrying these can succeed, because the cause is transient or external.
RETRYABLE = frozenset({"timeout", "rate_limit", "network"})

#: Retrying these cannot succeed: the request itself is wrong.
PERMANENT = frozenset({"auth", "not_found", "bad_request", "header_non_ascii",
                       "empty_output", "budget", "unspecified"})

#: Wording we do not recognise. Worth exactly one more try: a transient fault
#: often arrives as an unfamiliar message, while a permanent one repeats word for
#: word, and three identical failures teach nobody anything.
RETRY_ONCE = frozenset({"unknown"})

_PATTERNS = (
    # A non-ASCII value in a header is the failure that looks like a mystery:
    # the call is well formed, the model exists, and it still refuses. Name it
    # so the caller fixes the identifier instead of retrying forever. The match
    # stays narrow — "header value too long" is a bad request, not this.
    ("header_non_ascii", re.compile(
        r"non[-_ ]?ascii|illegal header|unicodeencodeerror|codec can't encode"
        r"|非\s*ascii|请改用 ascii", re.I)),
    ("rate_limit", re.compile(r"\b429\b|rate[- ]?limit|too many requests|quota", re.I)),
    ("auth", re.compile(r"\b401\b|\b403\b|unauthor|forbidden|invalid api key|api key", re.I)),
    ("not_found", re.compile(r"\b404\b|not found|no such model|is not available", re.I)),
    ("budget", re.compile(r"max turns|turn limit|turn budget|out of turns|轮次预算", re.I)),
    ("timeout", re.compile(r"timeout|timed out|deadline|IDLE|超时|僵死", re.I)),
    ("network", re.compile(
        r"connection|connect|network|econn|socket|dns|proxy|getaddrinfo"
        r"|eaddrinuse|address already in use", re.I)),
    ("bad_request", re.compile(r"\b400\b|bad request|invalid argument|malformed", re.I)),
)


def classify_error(message: str, ok: bool | None = None) -> str:
    """Return one of the kinds above.

    ``empty_output`` is reserved for a call that reported success and returned
    nothing. A provider that failed with an empty message is ``unspecified`` —
    a different fact with a different next step.
    """
    text = (message or "").strip()
    if not text:
        return "empty_output" if ok else "unspecified"
    for kind, pattern in _PATTERNS:
        if pattern.search(text):
            return kind
    return "unknown"


def is_retryable(kind: str, attempts: int = 1) -> bool:
    """``attempts`` counts the tries already made, 1-based."""
    if kind in RETRYABLE:
        return True
    return kind in RETRY_ONCE and attempts <= 1


def backoff_seconds(attempt: int, base: float = 2.0, cap: float = 30.0) -> float:
    """Exponential, capped. ``attempt`` is 1-based; a non-positive base means no wait."""
    if attempt < 1 or base <= 0:
        return 0.0
    return min(cap, base * (2 ** (attempt - 1)))
