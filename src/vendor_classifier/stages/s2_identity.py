"""Stage 2 - Identity Resolution.

`Mapping` already collapses raw source-system rows to a Master_ID, so the
hard work is largely done. Our job here is to:

1. For each cluster, compute the rapidfuzz token-set ratio across the raw
   source-system names; if names diverge beyond the threshold, escalate
   to the LLM.
2. Emit an `IdentityClusters` table for the output workbook and the
   Streamlit review UI.
"""

from __future__ import annotations

import pandas as pd
from rapidfuzz import fuzz

from ..config import IDENTITY_AMBIGUOUS_HI, IDENTITY_AMBIGUOUS_LO
from ..llm.client import LLMClient
from ..types import IdentityVerdict
from .state import PipelineState


def _cluster_score(rows_names: list[str]) -> float:
    if len(rows_names) <= 1:
        return 100.0
    norm = [n.lower() for n in rows_names if isinstance(n, str)]
    if len(norm) <= 1:
        return 100.0
    pairs: list[float] = []
    for i in range(len(norm)):
        for j in range(i + 1, len(norm)):
            pairs.append(fuzz.token_set_ratio(norm[i], norm[j]))
    return sum(pairs) / len(pairs) if pairs else 100.0


def run(state: PipelineState, llm: LLMClient) -> None:
    rows: list[dict] = []
    n_escalated = 0
    n_low = 0
    for cand in state.candidates.values():
        names = [r.raw_name for r in cand.identity_cluster.rows if r.raw_name]
        score = _cluster_score(names + [cand.canonical_name])
        cand.identity_cluster.fuzzy_score = score

        if IDENTITY_AMBIGUOUS_LO <= score < IDENTITY_AMBIGUOUS_HI:
            verdict = llm.classify_identity(cand.identity_cluster)
            n_escalated += 1
        elif score < IDENTITY_AMBIGUOUS_LO:
            verdict = llm.classify_identity(cand.identity_cluster)
            n_escalated += 1
            n_low += 1
        else:
            verdict = IdentityVerdict(
                same_vendor=True,
                confidence=1.0,
                rationale=f"High fuzzy match (score {score:.0f}); auto-confirmed.",
            )
        cand.identity_verdict = verdict

        rows.append(
            {
                "Master_ID": cand.master_id,
                "Canonical_Name": cand.canonical_name,
                "Source_Rows": len(cand.identity_cluster.rows),
                "Fuzzy_Score": round(score, 1),
                "LLM_Same_Vendor": verdict.same_vendor,
                "LLM_Confidence": round(verdict.confidence, 2),
                "Rationale": verdict.rationale,
                "Members": " | ".join(
                    f"{r.source}:{r.raw_name}" for r in cand.identity_cluster.rows
                ),
            }
        )

    state.identity_clusters_df = pd.DataFrame(rows)
    state.stage_metrics["s2_identity"] = {
        "clusters": len(rows),
        "escalated_to_llm": n_escalated,
        "low_score": n_low,
    }


__all__ = ["run"]
