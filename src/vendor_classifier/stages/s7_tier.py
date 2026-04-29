"""Stage 7 - Tier engine.

For each vendor produces three tier signals:

- `bulk_tier`: lookup from `Unique Categories Tiering` (mirrors today's
  `Assigned Bulk Tier`).
- `rules_tier`: deterministic ZIP_Configuration trigger conditions applied
  to the questionnaire answers (when present).
- `llm_tier`: `LLMClient.classify_tier` verdict; in the mock this echoes
  the rules result with a Tier 1 ICT gold-list bump and a DORA floor.

`final_proposal = llm_tier`. `low_confidence = True` if the rules and the
LLM disagree, or LLM confidence < threshold. The Streamlit UI surfaces
all three so a human can approve, edit, or reject.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from ..config import LLM_CONFIDENCE_THRESHOLD, RECENT_ACTIVITY_MONTHS
from ..llm.client import LLMClient
from ..rules.tiering_rules import evaluate_rules
from ..types import TieringAnswers, VendorContext, Tier
from .state import PipelineState


_TIER_TEXT_TO_INT = {"tier 1": 1, "tier 2": 2, "tier 3": 3, "tier 4": 4}


def _parse_tier_text(v) -> Tier | None:
    if v is None or pd.isna(v):
        return None
    t = _TIER_TEXT_TO_INT.get(str(v).strip().lower())
    return t  # type: ignore[return-value]


def _answers_from_tiering_form(form_row: pd.Series | None) -> TieringAnswers:
    if form_row is None:
        return TieringAnswers()

    def _g(*keys: str):
        for k in keys:
            v = form_row.get(k)
            if v is not None and not pd.isna(v) and str(v).strip():
                return str(v).strip()
        return None

    pc_raw = _g("Process Class (auto)")
    pc = None
    if pc_raw:
        low = pc_raw.lower()
        if "non" in low:
            pc = "Non-Critical"
        elif "critical" in low:
            pc = "Critical"

    spof_raw = _g("Single Point of Failure and no feasible manual work around available")
    spof = None
    if spof_raw is not None:
        spof = spof_raw.strip().lower() in {"yes", "y", "true"}

    integ_raw = _g("System Integration")
    integ = None
    if integ_raw:
        low = integ_raw.lower()
        if "direct" in low:
            integ = "Direct Integration"
        elif "user" in low:
            integ = "User Access"
        elif "no" in low:
            integ = "No Access"

    sens_raw = _g("Data Sensitivity")
    sens = None
    if sens_raw:
        low = sens_raw.lower()
        if "no sens" in low or "no_sens" in low or low == "no sensitive data":
            sens = "No Sensitive Data"
        elif "confid" in low:
            sens = "Confidential Internal Data"
        elif "customer" in low or "personal" in low or "financ" in low:
            sens = "Customer Financial/Personal Data"

    repl_raw = _g("Replacement Timeframe")
    repl = None
    if repl_raw:
        low = repl_raw.lower().replace(" ", "")
        if ">6" in low or "6+" in low or "morethan6" in low:
            repl = ">6 Months"
        elif "1-6" in low or "1to6" in low or "1to6" in low:
            repl = "1-6 Months"
        elif "<30" in low or "30days" in low or "lessthan30" in low:
            repl = "<30 Days"

    return TieringAnswers(
        process_class=pc,  # type: ignore[arg-type]
        spof_no_workaround=spof,
        system_integration=integ,  # type: ignore[arg-type]
        data_sensitivity=sens,  # type: ignore[arg-type]
        replacement_timeframe=repl,  # type: ignore[arg-type]
    )


def run(state: PipelineState, llm: LLMClient) -> None:
    cat_to_tier = (
        state.category_lookup.tier_for_category if state.category_lookup else {}
    )

    # Index Tiering_Form by Vendor ID where possible, else by Vendor Name lower.
    tf = state.bundle.tiering_form
    by_id: dict[str, pd.Series] = {}
    by_name: dict[str, pd.Series] = {}
    if not tf.empty:
        for _, r in tf.iterrows():
            vid = r.get("Vendor ID")
            if vid is not None and not pd.isna(vid):
                by_id[str(vid).strip()] = r
            name = r.get("Vendor Name")
            if name is not None and not pd.isna(name):
                by_name[str(name).strip().lower()] = r

    tier1_gold_names = {
        str(n).strip().lower()
        for n in state.bundle.tier1_gold.get("Tier 1 Vendor", pd.Series([], dtype=str)).tolist()
    }

    # Recent BC postings count per master_id
    bc_counts: dict[str, int] = {}
    if "Master_ID" in state.bundle.bc.columns and "Posting_Date" in state.bundle.bc.columns:
        cutoff = datetime.now() - timedelta(days=RECENT_ACTIVITY_MONTHS * 30)
        b = state.bundle.bc.dropna(subset=["Posting_Date"])
        b = b[b["Posting_Date"] >= cutoff]
        bc_counts = b.groupby(b["Master_ID"].astype(str)).size().to_dict()

    n_disagreements = 0
    n_low_conf = 0

    for cand in state.candidates.values():
        # bulk_tier
        bulk = cat_to_tier.get(cand.category) if cand.category else None
        cand.bulk_tier = bulk

        # answers from Tiering_Form (by ID, then by name)
        form_row: pd.Series | None = by_id.get(cand.master_id)
        if form_row is None:
            form_row = by_name.get(cand.canonical_name.lower())
        answers = _answers_from_tiering_form(form_row)

        if answers.process_class:
            cand.criticality = answers.process_class
        elif bulk in (1, 2):
            cand.criticality = "Critical"
        elif bulk in (3, 4):
            cand.criticality = "Non-Critical"

        # rules_tier
        rules_verdict = evaluate_rules(answers, bulk_tier_fallback=bulk)
        cand.rules_tier = rules_verdict.tier
        cand.rules_reason = rules_verdict.reason

        # llm_tier
        is_gold = cand.canonical_name.strip().lower() in tier1_gold_names
        ctx = VendorContext(
            master_id=cand.master_id,
            canonical_name=cand.canonical_name,
            category=cand.category,
            bulk_tier=bulk,
            answers=answers,
            coupa_2025_spend_usd=cand.contract_value_usd,
            bc_postings_last_12mo=bc_counts.get(cand.master_id, 0),
            dora_ict_flag=cand.dora_ict_flag,
            is_tier1_gold_example=is_gold,
        )
        llm_verdict = llm.classify_tier(ctx)
        cand.llm_tier = llm_verdict.tier
        cand.llm_confidence = llm_verdict.confidence
        cand.llm_rationale = llm_verdict.reason

        cand.final_proposal = llm_verdict.tier

        if cand.llm_confidence is not None and cand.llm_confidence < LLM_CONFIDENCE_THRESHOLD:
            cand.low_confidence = True
            n_low_conf += 1
        if cand.rules_tier and cand.llm_tier and cand.rules_tier != cand.llm_tier:
            cand.low_confidence = True
            n_disagreements += 1

        # Existing Confirmed Tier from Tiering_Form is captured as a benchmark
        # field; the actual benchmark comparison happens in benchmark/validate.py.
        existing_calculated = (
            _parse_tier_text(form_row.get("Calculated Tier")) if form_row is not None else None
        )
        if existing_calculated is not None:
            cand.evidence_ids.append(f"Tiering_Form:Calculated Tier={existing_calculated}")

    state.stage_metrics["s7_tier"] = {
        "rules_vs_llm_disagreements": n_disagreements,
        "low_confidence": n_low_conf,
        "vendors": len(state.candidates),
    }


__all__ = ["run"]
