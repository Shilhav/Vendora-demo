"""LLM client Protocol used by the pipeline.

The pipeline never imports a concrete LLM provider directly. Instead it
holds an `LLMClient` and calls one of the four task methods. The current
v1 ships only the deterministic `MockLLMClient`; a real provider can be
plugged in behind the same Protocol once Security signs off.

PII redaction is enforced by the caller (`redaction.py`) BEFORE any call
to a real provider. The Mock does not need redaction because it never
leaves the process, but it accepts the redacted payload anyway so the
contract stays consistent.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..types import (
    CategoryContext,
    CategoryVerdict,
    HierarchyContext,
    HierarchyVerdict,
    IdentityCluster,
    IdentityVerdict,
    TierVerdict,
    VendorContext,
)


@runtime_checkable
class LLMClient(Protocol):
    """Four task methods, one per LLM-judgment moment in the pipeline."""

    def classify_identity(self, cluster: IdentityCluster) -> IdentityVerdict: ...
    def detect_hierarchy(self, ctx: HierarchyContext) -> HierarchyVerdict: ...
    def normalize_category(self, ctx: CategoryContext) -> CategoryVerdict: ...
    def classify_tier(self, ctx: VendorContext) -> TierVerdict: ...


__all__ = ["LLMClient"]
