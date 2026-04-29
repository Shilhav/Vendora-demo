"""Workbook readers and writers.

The two source workbooks have a few quirks that we hide here so the rest of
the pipeline can treat them as well-typed dataframes:

- `Master Sheet` and `Tiering_Form` use a 2-row banner header (row 1 = section
  banner, row 2 = real headers). We pass `header=1` and rename the first
  column from "Stephanie Paciulla" (analyst tag) to "Master_ID".
- `Mapping` has a side panel of "Vendors to be added to Mapping List" that we
  drop; we keep only the canonical 5 columns (Vendor_Name_Raw, Source_System,
  System_ID, Master_Vendor_Name, Master_ID).
- `Tier 1 Vendors` has trailing whitespace in two header names; we strip them.
- `ZIP_Configuration` is non-tabular (mixes intake form rows and tier rules).
  We do NOT try to parse it as a table; the canonical Tier 1-4 trigger
  conditions live in `rules/tiering_rules.py` instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd
from openpyxl import Workbook

from .config import RunConfig, SHEETS


@dataclass
class WorkbookBundle:
    """Everything S1 needs from both xlsx files, already cleaned."""

    master_sheet: pd.DataFrame  # canonical vendor table, keyed Master_ID
    mapping: pd.DataFrame  # source-system crosswalk
    categories: pd.DataFrame  # Unique Category -> Tier
    aux_lists: pd.DataFrame  # picklists (free-form)
    tiering_form: pd.DataFrame  # 448 filled rows are the benchmark
    changes: pd.DataFrame  # vendors awaiting Master_ID assignment

    coupa: pd.DataFrame
    bc: pd.DataFrame
    zip_intake: pd.DataFrame

    tier1_gold: pd.DataFrame  # Supporting Data 18-vendor gold list
    tier1_form: pd.DataFrame  # Supporting Data 17 filled Tiering_Form rows


def _strip_cols(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _read_master_sheet(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name=SHEETS.inv_master, header=1)
    # Column 0 is labeled with the analyst's name; in practice it's Master_ID.
    first = df.columns[0]
    if first != "Master_ID":
        df = df.rename(columns={first: "Master_ID"})
    df = _strip_cols(df)
    df = df[df["Master_ID"].notna()].copy()
    df["Master_ID"] = df["Master_ID"].astype(str).str.strip()
    return df


def _read_mapping(path: Path) -> pd.DataFrame:
    raw = pd.read_excel(path, sheet_name=SHEETS.inv_mapping, header=0)
    keep = [
        "Vendor_Name_Raw",
        "Source_System",
        "System_ID",
        "Master_Vendor_Name",
        "Master_ID",
    ]
    have = [c for c in keep if c in raw.columns]
    df = raw[have].copy()
    df = df[df["Master_ID"].notna()] if "Master_ID" in df.columns else df
    df = _strip_cols(df)
    if "Master_ID" in df.columns:
        df["Master_ID"] = df["Master_ID"].astype(str).str.strip()
    return df


def _read_categories(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name=SHEETS.inv_categories, header=0)
    df = _strip_cols(df)
    df = df.dropna(subset=["Unique Category"]).copy()
    df["Unique Category"] = df["Unique Category"].astype(str).str.strip()
    df["Tier"] = df["Tier"].astype(str).str.strip()
    return df


def _read_aux_lists(path: Path) -> pd.DataFrame:
    try:
        df = pd.read_excel(path, sheet_name=SHEETS.inv_aux, header=1)
    except Exception:
        df = pd.read_excel(path, sheet_name=SHEETS.inv_aux, header=0)
    return _strip_cols(df)


def _read_tiering_form(path: Path, sheet: str) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name=sheet, header=1)
    df = _strip_cols(df)
    if df.columns[0] in {"Unnamed: 0", "Stephanie Paciulla"}:
        df = df.rename(columns={df.columns[0]: "Master_ID"})
    if "Vendor Name" in df.columns:
        df = df[df["Vendor Name"].notna()].copy()
    return df


def _read_changes(path: Path) -> pd.DataFrame:
    try:
        df = pd.read_excel(path, sheet_name=SHEETS.inv_changes, header=0)
        return _strip_cols(df)
    except Exception:
        return pd.DataFrame()


def _read_coupa(path: Path, sheet: str) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name=sheet, header=0)
    df = _strip_cols(df)
    if "Master_ID" in df.columns:
        df["Master_ID"] = df["Master_ID"].astype(str).str.strip()
    return df


def _read_bc(path: Path, sheet: str) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name=sheet, header=0)
    df = _strip_cols(df)
    if "Master_ID" in df.columns:
        df["Master_ID"] = df["Master_ID"].astype(str).str.strip()
    if "Posting_Date" in df.columns:
        df["Posting_Date"] = pd.to_datetime(df["Posting_Date"], errors="coerce")
    return df


def _read_zip(path: Path, sheet: str) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name=sheet, header=0)
    df = _strip_cols(df)
    if "Master_ID" in df.columns:
        df["Master_ID"] = df["Master_ID"].astype(str).str.strip()
    return df


def _read_tier1_gold(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name=SHEETS.sup_tier1, header=0)
    df = _strip_cols(df)
    df = df.dropna(subset=["Tier 1 Vendor"]).copy()
    return df


def load_bundle(cfg: RunConfig) -> WorkbookBundle:
    inv = cfg.inventory_path
    sup = cfg.supporting_path

    if not inv.exists():
        raise FileNotFoundError(f"Inventory file not found: {inv}")
    if not sup.exists():
        raise FileNotFoundError(f"Supporting Data file not found: {sup}")

    return WorkbookBundle(
        master_sheet=_read_master_sheet(inv),
        mapping=_read_mapping(inv),
        categories=_read_categories(inv),
        aux_lists=_read_aux_lists(inv),
        tiering_form=_read_tiering_form(inv, SHEETS.inv_tiering_form),
        changes=_read_changes(inv),
        coupa=_read_coupa(inv, SHEETS.inv_coupa_latest),
        bc=_read_bc(inv, SHEETS.inv_bc_latest),
        zip_intake=_read_zip(inv, SHEETS.inv_zip_latest),
        tier1_gold=_read_tier1_gold(sup),
        tier1_form=_read_tiering_form(sup, SHEETS.sup_tiering_form),
    )


# --- Output ---------------------------------------------------------------

def write_candidates_xlsx(
    out_path: Path,
    sheets: dict[str, pd.DataFrame],
) -> None:
    """Persist the pipeline's per-stage tables as one xlsx."""

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        for name, df in sheets.items():
            safe = (name or "Sheet")[:31]
            df.to_excel(writer, sheet_name=safe, index=False)


def write_run_report(out_path: Path, lines: list[str]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


__all__ = [
    "WorkbookBundle",
    "load_bundle",
    "write_candidates_xlsx",
    "write_run_report",
]
