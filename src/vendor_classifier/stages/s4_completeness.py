"""Stage 4 - Completeness gaps.

Three independent checks:

1. Intake gap     - has BC/Coupa activity in last 12 months but no ZIP row.
2. Stale intake   - is in ZIP but no BC/Coupa activity in last STALE_ACTIVITY_YEARS.
3. Mapping debt   - in `Mapping` (or `Changes`) but missing from `Master Sheet`.

Each gap is recorded both on the per-vendor `VendorCandidate` (so the
review UI can show it) and in a flat `completeness_df` for export.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from ..config import RECENT_ACTIVITY_MONTHS, STALE_ACTIVITY_YEARS
from .state import PipelineState


def _now() -> datetime:
    return datetime.now()


def run(state: PipelineState) -> None:
    bundle = state.bundle
    now = _now()
    recent_cutoff = now - timedelta(days=RECENT_ACTIVITY_MONTHS * 30)
    stale_cutoff = now - timedelta(days=STALE_ACTIVITY_YEARS * 365)

    coupa_master_ids = (
        set(bundle.coupa["Master_ID"].astype(str)) if "Master_ID" in bundle.coupa.columns else set()
    )
    bc_master_ids = (
        set(bundle.bc["Master_ID"].astype(str)) if "Master_ID" in bundle.bc.columns else set()
    )
    zip_master_ids = (
        set(bundle.zip_intake["Master_ID"].astype(str))
        if "Master_ID" in bundle.zip_intake.columns
        else set()
    )

    # Recent BC activity per Master_ID
    bc_recent: set[str] = set()
    bc_stale_only: set[str] = set()
    if "Master_ID" in bundle.bc.columns and "Posting_Date" in bundle.bc.columns:
        bc_dates = bundle.bc.dropna(subset=["Posting_Date"]).copy()
        bc_recent = set(
            bc_dates[bc_dates["Posting_Date"] >= recent_cutoff]["Master_ID"].astype(str)
        )
        all_with_dates = set(bc_dates["Master_ID"].astype(str))
        bc_stale_only = all_with_dates - bc_recent

    # Recent Coupa activity per Master_ID
    coupa_recent: set[str] = set()
    if "Master_ID" in bundle.coupa.columns and "PO Created Date" in bundle.coupa.columns:
        coupa_dates = bundle.coupa.copy()
        coupa_dates["PO Created Date"] = pd.to_datetime(
            coupa_dates["PO Created Date"], errors="coerce"
        )
        coupa_dates = coupa_dates.dropna(subset=["PO Created Date"])
        coupa_recent = set(
            coupa_dates[coupa_dates["PO Created Date"] >= recent_cutoff]["Master_ID"].astype(str)
        )

    master_set = set(state.candidates.keys())
    rows: list[dict] = []
    n_intake_gap = n_stale = n_mapping_debt = 0

    for cand in state.candidates.values():
        mid = cand.master_id
        cand.presence_zip = mid in zip_master_ids
        cand.presence_bc = mid in bc_master_ids
        cand.presence_coupa = mid in coupa_master_ids

        flag: str | None = None
        in_recent = mid in bc_recent or mid in coupa_recent
        if in_recent and not cand.presence_zip:
            flag = "intake_gap"
            n_intake_gap += 1
        elif cand.presence_zip and not in_recent and (mid in bc_stale_only):
            flag = "stale_intake"
            n_stale += 1
        cand.completeness_flag = flag

        if flag:
            rows.append(
                {
                    "Master_ID": mid,
                    "Canonical_Name": cand.canonical_name,
                    "Gap": flag,
                    "In_ZIP": cand.presence_zip,
                    "In_BC": cand.presence_bc,
                    "In_Coupa": cand.presence_coupa,
                    "Recent_Activity": in_recent,
                }
            )

    # Mapping debt: vendors in Mapping but no Master Sheet row
    if "Master_ID" in bundle.mapping.columns:
        mapping_ids = set(bundle.mapping["Master_ID"].astype(str))
        debt_ids = mapping_ids - master_set
        for mid in sorted(debt_ids):
            n_mapping_debt += 1
            rows.append(
                {
                    "Master_ID": mid,
                    "Canonical_Name": "(no Master Sheet row)",
                    "Gap": "mapping_debt",
                    "In_ZIP": mid in zip_master_ids,
                    "In_BC": mid in bc_master_ids,
                    "In_Coupa": mid in coupa_master_ids,
                    "Recent_Activity": (mid in bc_recent) or (mid in coupa_recent),
                }
            )

    # Changes-sheet entries (vendors awaiting Master_ID assignment)
    if not bundle.changes.empty:
        for _, r in bundle.changes.iterrows():
            name = next(
                (str(v) for v in r.values if isinstance(v, str) and v.strip()),
                "(unnamed)",
            )
            rows.append(
                {
                    "Master_ID": "(pending)",
                    "Canonical_Name": name,
                    "Gap": "awaiting_master_id",
                    "In_ZIP": False,
                    "In_BC": False,
                    "In_Coupa": False,
                    "Recent_Activity": False,
                }
            )

    state.completeness_df = pd.DataFrame(rows)
    state.stage_metrics["s4_completeness"] = {
        "intake_gap": n_intake_gap,
        "stale_intake": n_stale,
        "mapping_debt": n_mapping_debt,
        "changes_pending": len(bundle.changes),
    }


__all__ = ["run"]
