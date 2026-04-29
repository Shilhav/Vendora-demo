"""Deterministic Mock LLM.

Implements the same Protocol as a real provider but never makes a network
call. Verdicts are derived from the same deterministic rules the pipeline
uses elsewhere; rationale strings are templated. This is enough to:

- Demo the full pipeline + Streamlit UI offline.
- Drive integration tests without flaky external dependencies.
- Validate the prompt structure (we can swap the mock for a real provider
  without changing any caller code).
"""

from __future__ import annotations

from rapidfuzz import fuzz

from ..rules.tiering_rules import evaluate_rules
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


class MockLLMClient:
    """Deterministic stand-in for a real LLM provider."""

    def classify_identity(self, cluster: IdentityCluster) -> IdentityVerdict:
        if not cluster.rows:
            return IdentityVerdict(
                same_vendor=True,
                confidence=0.5,
                rationale="No source rows to compare; assuming canonical row only.",
            )

        names = [r.raw_name for r in cluster.rows if r.raw_name]
        if len(names) <= 1:
            return IdentityVerdict(
                same_vendor=True,
                confidence=0.95,
                rationale=f"Single source row matches canonical '{cluster.canonical_name}'.",
            )

        norm = [n.lower() for n in names]
        scores: list[float] = []
        for i in range(len(norm)):
            for j in range(i + 1, len(norm)):
                scores.append(fuzz.token_set_ratio(norm[i], norm[j]))
        avg = sum(scores) / len(scores) if scores else 100.0

        if avg >= 90:
            return IdentityVerdict(
                same_vendor=True,
                confidence=min(1.0, avg / 100.0),
                rationale=(
                    f"Source-system names are highly similar (avg token-set ratio {avg:.0f}); "
                    f"safe to treat as one vendor."
                ),
            )
        if avg >= 70:
            return IdentityVerdict(
                same_vendor=True,
                confidence=avg / 100.0,
                rationale=(
                    f"Source-system names are similar (avg token-set ratio {avg:.0f}). "
                    f"Likely same vendor; recommend human spot-check."
                ),
            )
        return IdentityVerdict(
            same_vendor=False,
            confidence=1.0 - (avg / 100.0),
            rationale=(
                f"Source-system names diverge (avg token-set ratio {avg:.0f}). "
                f"Possible cross-mapping error; recommend human review."
            ),
        )

    def detect_hierarchy(self, ctx: HierarchyContext) -> HierarchyVerdict:
        signals = " ".join(
            filter(
                None,
                [
                    str(ctx.notes_flags or ""),
                    str(ctx.reseller_flag or ""),
                    str(ctx.resell_for or ""),
                    str(ctx.tier1_notes or ""),
                    " ".join(ctx.coupa_item_desc_samples[:5]),
                ],
            )
        ).lower()

        if str(ctx.reseller_flag).strip().upper() == "Y":
            parent = (
                ctx.resell_for.strip()
                if ctx.resell_for and isinstance(ctx.resell_for, str)
                else None
            )
            return HierarchyVerdict(
                is_reseller=True,
                parent=parent,
                confidence=0.95,
                rationale=f"Master Sheet `Reseller (Y/N)` flag is Y; resells for {parent}.",
            )

        for marker in ("resold", "reseller", "via terasky", "ibm israel"):
            if marker in signals:
                return HierarchyVerdict(
                    is_reseller=True,
                    parent=None,
                    confidence=0.7,
                    rationale=(
                        f"Free-text contains reseller marker '{marker}'; flag for human review."
                    ),
                )

        return HierarchyVerdict(
            is_reseller=False,
            parent=None,
            confidence=0.6,
            rationale="No reseller / parent signals detected.",
        )

    def normalize_category(self, ctx: CategoryContext) -> CategoryVerdict:
        if not ctx.candidates:
            return CategoryVerdict(
                category="Other",
                confidence=0.0,
                rationale="No candidate categories provided.",
            )
        if not isinstance(ctx.free_text, str) or not ctx.free_text.strip():
            return CategoryVerdict(
                category=ctx.candidates[0],
                confidence=0.0,
                rationale="Free text is empty; falling back to first candidate.",
            )
        scorer = fuzz.token_set_ratio
        free_lc = ctx.free_text.lower()
        scored = [(c, scorer(free_lc, c.lower())) for c in ctx.candidates]
        scored.sort(key=lambda x: x[1], reverse=True)
        best, score = scored[0]
        confidence = score / 100.0
        return CategoryVerdict(
            category=best,
            confidence=confidence,
            rationale=(
                f"Best fuzzy token-set match against canonical category list: "
                f"'{best}' (score {score:.0f})."
            ),
        )

    def classify_tier(self, ctx: VendorContext) -> TierVerdict:
        verdict = evaluate_rules(ctx.answers, bulk_tier_fallback=ctx.bulk_tier)

        bumped = False
        if ctx.is_tier1_gold_example and verdict.tier > 1:
            bumped = True
            verdict = TierVerdict(
                tier=1,
                confidence=0.95,
                reason=(
                    f"On the Supporting Data Tier 1 ICT gold list. Overriding rule "
                    f"output ({verdict.tier}) -> Tier 1. Rule said: {verdict.reason}"
                ),
                evidence_ids=verdict.evidence_ids,
            )

        if str(ctx.dora_ict_flag).strip().upper() == "Y" and verdict.tier > 1 and not bumped:
            verdict = TierVerdict(
                tier=min(2, verdict.tier),  # type: ignore[arg-type]
                confidence=max(0.7, verdict.confidence),
                reason=verdict.reason + " | DORA ICT flag is Y; floor at Tier 2.",
                evidence_ids=verdict.evidence_ids,
            )

        return verdict


__all__ = ["MockLLMClient"]
