"""Top-level pipeline orchestration.

`run_pipeline(cfg, llm)` returns a `PipelineState` that contains everything
the persistence layer needs to write `candidates.xlsx` and `run_report.md`.
"""

from __future__ import annotations

import pandas as pd

from .benchmark.validate import confusion_matrix, evaluate
from .config import RunConfig
from .io_xlsx import load_bundle, write_candidates_xlsx, write_run_report
from .llm.client import LLMClient
from .llm.mock import MockLLMClient
from .selectors.curated_set import filter_bundle_to_master_ids, select_curated_master_ids
from .stages import s1_load, s2_identity, s3_hierarchy, s4_completeness, s5_normalize, s6_enrich, s7_tier
from .stages.state import PipelineState


def _df_to_markdown(df: pd.DataFrame) -> str:
    """Tiny markdown table renderer (avoids the `tabulate` dependency)."""
    if df.empty:
        return ""
    cols = [df.index.name or ""] + [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |"]
    lines.append("|" + "|".join(["---"] * len(cols)) + "|")
    for idx, row in df.iterrows():
        vals = [str(idx)] + [str(v) for v in row.tolist()]
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines)


def _candidates_dataframe(state: PipelineState) -> pd.DataFrame:
    rows: list[dict] = []
    for cand in state.candidates.values():
        rows.append(
            {
                "Master_ID": cand.master_id,
                "Canonical_Name": cand.canonical_name,
                "Category": cand.category,
                "Category_Source": cand.category_source,
                "Category_Confidence": cand.category_confidence,
                "In_Scope": cand.in_scope,
                "Presence_ZIP": cand.presence_zip,
                "Presence_BC": cand.presence_bc,
                "Presence_Coupa": cand.presence_coupa,
                "Completeness_Flag": cand.completeness_flag,
                "Location": cand.location,
                "Contract_Date": cand.contract_date,
                "Renewal_Date": cand.renewal_date,
                "Termination_Date": cand.termination_date,
                "Contract_Value_USD": cand.contract_value_usd,
                "Regulatory_Exposure": cand.regulatory_exposure,
                "Criticality": cand.criticality,
                "DORA_ICT": cand.dora_ict_flag,
                "Reseller": cand.reseller_flag,
                "OSP": cand.osp_flag,
                "Risk_Score": cand.risk_score,
                "In_Panorays_DD": cand.in_panorays_dd,
                "In_Panorays_Cyber": cand.in_panorays_cyber,
                "Last_Cyber_Review_Date": cand.last_cyber_review_date,
                "Bulk_Tier": cand.bulk_tier,
                "Rules_Tier": cand.rules_tier,
                "LLM_Tier": cand.llm_tier,
                "LLM_Confidence": cand.llm_confidence,
                "Final_Proposal": cand.final_proposal,
                "Low_Confidence": cand.low_confidence,
                "LLM_Rationale": cand.llm_rationale,
                "Rules_Reason": cand.rules_reason,
                "Identity_Score": cand.identity_cluster.fuzzy_score,
                "Is_Reseller_LLM": (
                    cand.hierarchy_verdict.is_reseller if cand.hierarchy_verdict else None
                ),
                "Hierarchy_Parent": (
                    cand.hierarchy_verdict.parent if cand.hierarchy_verdict else None
                ),
            }
        )
    return pd.DataFrame(rows)


def run_pipeline(cfg: RunConfig, llm: LLMClient | None = None) -> PipelineState:
    bundle = load_bundle(cfg)

    if not cfg.full:
        master_ids = select_curated_master_ids(
            bundle,
            edge_cases=cfg.edge_cases,
        )
        bundle = filter_bundle_to_master_ids(bundle, master_ids)

    llm = llm or MockLLMClient()

    state = s1_load.run(bundle)
    s2_identity.run(state, llm)
    s3_hierarchy.run(state, llm)
    s4_completeness.run(state)
    s5_normalize.run(state, llm)
    s6_enrich.run(state)
    s7_tier.run(state, llm)
    evaluate(state)
    return state


def write_outputs(state: PipelineState, cfg: RunConfig) -> None:
    sheets = {
        "Vendors": _candidates_dataframe(state),
        "IdentityClusters": state.identity_clusters_df,
        "Hierarchy": state.hierarchy_df,
        "Completeness Gaps": state.completeness_df,
        "Scope Conflicts": state.scope_conflicts_df,
        "Duplicate Tools": state.duplicate_tools_df,
        "Unmapped": state.unmapped_df,
    }
    if not state.benchmark_df.empty:
        sheets["Benchmark"] = state.benchmark_df
        cm = confusion_matrix(state.benchmark_df)
        if not cm.empty:
            sheets["Confusion Matrix"] = cm.reset_index()

    write_candidates_xlsx(cfg.candidates_xlsx, sheets)

    lines = ["# Vendora - Run Report", ""]
    for stage, metrics in state.stage_metrics.items():
        lines.append(f"## {stage}")
        for k, v in metrics.items():
            lines.append(f"- {k}: {v}")
        lines.append("")
    if not state.benchmark_df.empty:
        cm = confusion_matrix(state.benchmark_df)
        if not cm.empty:
            lines.append("## Confusion matrix")
            lines.append("")
            lines.append(_df_to_markdown(cm))
            lines.append("")
    write_run_report(cfg.run_report_md, lines)


__all__ = ["run_pipeline", "write_outputs"]
