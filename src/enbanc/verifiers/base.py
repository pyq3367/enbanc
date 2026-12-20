"""Verifier interface: the real extension point.

A verifier answers one question mechanically: "does this artifact meet the
criteria I can check without a model?" Anything it flags is a fact, not an
opinion, so the judge cannot overrule it.

Why this is the extension point and not the provider: swapping models changes
who writes and who reads. Swapping verifiers changes what "done" means. The
second is what makes enbanc usable for documents, pages and decks instead of
only for code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

SEVERITIES = ("high", "medium", "low")

# Process artifacts and binary outputs are not deliverables for a text verifier.
# Naming rule mirrors the run records written by enbanc itself (2026-12-20):
# an audit run whose input was `review-input-r2.md` was checked as if it were
# the artifact, and a preview PNG read as text produced a "placeholder" high.
_PROCESS_PREFIXES = ("review-", "review_", "review-input", "review-packet",
                     "route-r", "requirement")
_PROCESS_NAMES = {"state.json", "queue.json", "mandate.json", "progress.txt"}
_BINARY_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico",
                    ".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt", ".zip",
                    ".7z", ".gz", ".tar", ".rar", ".mp4", ".mov", ".mkv", ".avi",
                    ".woff", ".woff2", ".ttf", ".otf", ".exe", ".dll", ".so", ".bin"}


def is_process_artifact(path) -> bool:
    """True for run bookkeeping (state, reviews, routes) rather than an artifact."""
    name = Path(str(path)).name.lower()
    return name in _PROCESS_NAMES or name.startswith(_PROCESS_PREFIXES) or name.endswith(".log")


def is_binary_artifact(path) -> bool:
    """True for formats a text verifier cannot read; judges the visual output."""
    return Path(str(path)).suffix.lower() in _BINARY_SUFFIXES


@dataclass
class Finding:
    type: str          # missing | fact | logic | scope | format | risk
    where: str
    detail: str
    severity: str = "medium"
    evidence: str = ""
    source: str = "verifier"

    def as_issue(self) -> dict:
        return {
            "type": self.type,
            "where": self.where,
            "detail": self.detail,
            "severity": self.severity if self.severity in SEVERITIES else "medium",
            "evidence": self.evidence,
            "source": self.source,
        }


class Verifier(Protocol):
    name: str
    suffixes: tuple[str, ...]

    def check(self, artifact: Path, criteria: list[str] | None = None) -> list[Finding]:
        ...


@dataclass
class Result:
    verifier: str
    findings: list[Finding] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return any(f.severity == "high" for f in self.findings)
