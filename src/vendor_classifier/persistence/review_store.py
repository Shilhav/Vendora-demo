"""ReviewStore: persistence for human approval decisions.

The pipeline produces tier *proposals*; the human is the final classifier.
Decisions are persisted as an append-only JSONL audit log so we have a
complete history of who approved what, when, and (if edited) what the
LLM had originally proposed.

Persistence is hidden behind a small Protocol so we can swap to SQLite or
to a Master Sheet writeback later without touching the pipeline or the
Streamlit UI.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional, Protocol, runtime_checkable

from ..types import Tier


@dataclass
class ReviewDecision:
    master_id: str
    canonical_name: str
    decision: str  # "approve" | "edit" | "reject"
    proposed_tier: Optional[Tier] = None
    final_tier: Optional[Tier] = None
    reviewer: str = "anonymous"
    notes: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict:
        return asdict(self)


@runtime_checkable
class ReviewStore(Protocol):
    def append(self, d: ReviewDecision) -> None: ...
    def all(self) -> list[ReviewDecision]: ...
    def latest_by_master_id(self) -> dict[str, ReviewDecision]: ...


class JsonlReviewStore:
    """Append-only JSONL implementation. One decision per line."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch()

    def append(self, d: ReviewDecision) -> None:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(d.to_dict(), ensure_ascii=False) + "\n")

    def all(self) -> list[ReviewDecision]:
        out: list[ReviewDecision] = []
        if not self.path.exists():
            return out
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    out.append(ReviewDecision(**obj))
                except Exception:
                    continue
        return out

    def latest_by_master_id(self) -> dict[str, ReviewDecision]:
        latest: dict[str, ReviewDecision] = {}
        for d in self.all():
            latest[d.master_id] = d
        return latest


def to_jsonl(decisions: Iterable[ReviewDecision], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for d in decisions:
            fh.write(json.dumps(d.to_dict(), ensure_ascii=False) + "\n")


__all__ = ["ReviewDecision", "ReviewStore", "JsonlReviewStore", "to_jsonl"]
