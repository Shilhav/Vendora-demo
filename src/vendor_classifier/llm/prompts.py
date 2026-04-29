"""Prompt templates for the four LLM task methods.

The Mock client uses these only to construct readable rationale strings.
A real provider will use them to format the actual model input. Keeping
them here means the Streamlit UI can show users exactly what would be
sent (after redaction).
"""

from __future__ import annotations

from ..types import (
    CategoryContext,
    HierarchyContext,
    IdentityCluster,
    VendorContext,
)


SYSTEM_PROMPT = (
    "You are an expert Third-Party Risk Management analyst at Payoneer. "
    "You apply Payoneer's Tier 1-4 vendor classification methodology and "
    "the DORA ICT framework. Be conservative: prefer flagging low confidence "
    "over guessing. Never include PII in your rationale."
)


def identity_prompt(cluster: IdentityCluster) -> str:
    rows_summary = "\n".join(
        f"- {r.source} ({r.system_id}): {r.raw_name}" for r in cluster.rows
    )
    return (
        f"Are these source-system records for the SAME real-world vendor?\n"
        f"Master_ID: {cluster.master_id}\n"
        f"Canonical name: {cluster.canonical_name}\n"
        f"Fuzzy score: {cluster.fuzzy_score}\n\n"
        f"Records:\n{rows_summary}\n\n"
        f"Reply with same_vendor (yes/no), confidence (0-1) and a short rationale."
    )


def hierarchy_prompt(ctx: HierarchyContext) -> str:
    samples = "\n".join(f"- {s}" for s in ctx.coupa_item_desc_samples[:5])
    return (
        f"Is '{ctx.canonical_name}' a reseller, subsidiary, or a top-level vendor?\n"
        f"Reseller flag: {ctx.reseller_flag}\n"
        f"Resell_For: {ctx.resell_for}\n"
        f"NotesFlags: {ctx.notes_flags}\n"
        f"Tier 1 Notes: {ctx.tier1_notes}\n"
        f"Coupa Item/Desc samples:\n{samples}\n\n"
        f"Reply with is_reseller (yes/no), parent canonical name, confidence, rationale."
    )


def category_prompt(ctx: CategoryContext) -> str:
    cands = ", ".join(ctx.candidates[:30])
    return (
        f"Map this free-text vendor description to ONE of the canonical "
        f"categories.\n\nDescription: {ctx.free_text!r}\n"
        f"Allowed categories: {cands}\n\n"
        f"Reply with category, confidence (0-1), rationale."
    )


def tier_prompt(ctx: VendorContext) -> str:
    a = ctx.answers
    return (
        f"Classify vendor {ctx.canonical_name} (Master_ID {ctx.master_id}) "
        f"into Tier 1/2/3/4 using Payoneer's methodology.\n\n"
        f"Category: {ctx.category}\n"
        f"Bulk tier (from category lookup): {ctx.bulk_tier}\n"
        f"Process Class: {a.process_class}\n"
        f"SPOF (no workaround): {a.spof_no_workaround}\n"
        f"System Integration: {a.system_integration}\n"
        f"Data Sensitivity: {a.data_sensitivity}\n"
        f"Replacement Timeframe: {a.replacement_timeframe}\n"
        f"DORA ICT flag: {ctx.dora_ict_flag}\n"
        f"2025 Coupa spend (USD): {ctx.coupa_2025_spend_usd}\n"
        f"BC postings last 12 months: {ctx.bc_postings_last_12mo}\n"
        f"Tier 1 ICT gold-list match: {ctx.is_tier1_gold_example}\n\n"
        f"Methodology:\n"
        f"- Tier 1: Critical + SPOF + no workaround\n"
        f"- Tier 2: Critical with redundancy, OR Non-Critical + Integration + Sensitive + Replacement >6mo\n"
        f"- Tier 3: Non-Critical + No Integration + No Sensitive + Replacement 1-6mo\n"
        f"- Tier 4: Non-Critical + No Integration + No Sensitive + Replacement <30 Days\n\n"
        f"Reply with tier (1-4), confidence (0-1), reason."
    )


__all__ = [
    "SYSTEM_PROMPT",
    "identity_prompt",
    "hierarchy_prompt",
    "category_prompt",
    "tier_prompt",
]
