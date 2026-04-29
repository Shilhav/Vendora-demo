"""Pick the ~120-vendor curated demo set.

Composition (per the plan):
- The 18 Tier 1 ICT vendors from Supporting Data `Tier 1 Vendors`.
- The top N (default 100) master vendors by total 2025 USD spend
  (sum of Coupa `PO Amount in $` for PO Created Date in 2025).
- A small list of explicit edge cases (Aryaka, Reblaze, NS1/IBM, Google
  Cloud) so the demo can showcase known interesting cases.

Returns a set of `Master_ID`s. Used by S1 to filter the canonical vendor
table when `cfg.full == False`.
"""

from __future__ import annotations

from typing import Iterable

import pandas as pd
from rapidfuzz import fuzz, process

from ..config import CURATED_TOP_N_BY_SPEND, RunConfig
from ..io_xlsx import WorkbookBundle


def _coupa_2025_spend_by_master(coupa: pd.DataFrame) -> pd.Series:
    if coupa.empty or "Master_ID" not in coupa.columns:
        return pd.Series(dtype=float)
    df = coupa.copy()
    if "PO Created Date" in df.columns:
        df["PO Created Date"] = pd.to_datetime(df["PO Created Date"], errors="coerce")
        df = df[df["PO Created Date"].dt.year == 2025]
    amount_col = "PO Amount in $" if "PO Amount in $" in df.columns else None
    if amount_col is None:
        return pd.Series(dtype=float)
    df[amount_col] = pd.to_numeric(df[amount_col], errors="coerce").fillna(0.0)
    return df.groupby("Master_ID")[amount_col].sum().sort_values(ascending=False)


def _match_name_to_master(
    name: str,
    master_sheet: pd.DataFrame,
) -> str | None:
    if not isinstance(name, str) or not name.strip():
        return None
    choices_raw = master_sheet["Master_Vendor_Name"].astype(str).str.strip().tolist()
    ids = master_sheet["Master_ID"].astype(str).tolist()
    choices_lc = [c.lower() for c in choices_raw]
    match = process.extractOne(name.lower(), choices_lc, scorer=fuzz.token_set_ratio)
    if match is None:
        return None
    _, score, idx = match
    if score >= 80:
        return ids[idx]
    return None


def select_curated_master_ids(
    bundle: WorkbookBundle,
    *,
    top_n_by_spend: int = CURATED_TOP_N_BY_SPEND,
    edge_cases: Iterable[str] = (),
) -> list[str]:
    selected: list[str] = []

    spend = _coupa_2025_spend_by_master(bundle.coupa)
    selected.extend(spend.head(top_n_by_spend).index.tolist())

    for name in bundle.tier1_gold["Tier 1 Vendor"].astype(str).tolist():
        mid = _match_name_to_master(name, bundle.master_sheet)
        if mid:
            selected.append(mid)

    for name in edge_cases:
        mid = _match_name_to_master(name, bundle.master_sheet)
        if mid:
            selected.append(mid)

    seen: set[str] = set()
    deduped: list[str] = []
    for mid in selected:
        if mid and mid not in seen:
            seen.add(mid)
            deduped.append(mid)
    return deduped


def filter_bundle_to_master_ids(
    bundle: WorkbookBundle,
    master_ids: list[str],
) -> WorkbookBundle:
    """Return a new bundle restricted to the given Master_IDs.

    Reference tables (categories, ZIP_Configuration rules, tier1_gold) are
    untouched - they are global. Per-vendor tables (master_sheet, mapping,
    coupa, bc, zip_intake, tiering_form) are filtered.
    """
    keep = set(master_ids)

    def _filter(df: pd.DataFrame, col: str = "Master_ID") -> pd.DataFrame:
        if col in df.columns:
            return df[df[col].astype(str).isin(keep)].copy()
        return df

    return WorkbookBundle(
        master_sheet=_filter(bundle.master_sheet),
        mapping=_filter(bundle.mapping),
        categories=bundle.categories,
        aux_lists=bundle.aux_lists,
        tiering_form=bundle.tiering_form,
        changes=bundle.changes,
        coupa=_filter(bundle.coupa),
        bc=_filter(bundle.bc),
        zip_intake=_filter(bundle.zip_intake),
        tier1_gold=bundle.tier1_gold,
        tier1_form=bundle.tier1_form,
    )


__all__ = ["select_curated_master_ids", "filter_bundle_to_master_ids"]
