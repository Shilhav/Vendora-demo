"""Produce a redacted copy of the Vendora dataset for public-cloud demos.

Reads the real candidates.xlsx (pipeline output) and Vendor Inventory xlsx
(source data the Evidence pane uses) and emits two scrubbed workbooks under
``demo/`` that are safe to publish to GitHub + Streamlit Community Cloud.

What gets transformed
---------------------
* Vendor names         -> ``Vendor #<HMAC-SHA256(name, salt)[:8]>``  (deterministic)
* Master_IDs           -> ``D<HMAC-SHA256(master_id, salt)[:6]>``     (deterministic)
* Monetary amounts     -> bucketed to a band midpoint (preserves Pareto)
* Dates                -> rounded to first-of-month
* High-risk free text  -> dropped (Tiering_Form descriptions, Coupa item/desc/email)
* Other free text      -> name substitution applied (rationales, reasons)

The salt is read from ``VENDORA_REDACT_SALT``. If unset, one is generated and
written to ``demo/.salt`` (gitignored). Re-runs with the same salt are stable.

Run from the ``tools/vendor_classifier`` directory:

    python scripts/redact_for_demo.py \
        --candidates out/candidates.xlsx \
        --inventory  "../../Source Materials/Vendor Inventory_March 2026.xlsx" \
        --out demo
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import os
import re
import secrets
import sys
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------------------
# Spend buckets: edges in USD, label, and midpoint we substitute back in.
# Midpoints are picked so that aggregate charts (Pareto, by-tier, by-category)
# still tell roughly the same story but no individual spend leaks.
# ---------------------------------------------------------------------------
SPEND_BUCKETS: list[tuple[float, float, str, float]] = [
    (0.0,            10_000.0,    "<$10k",        5_000.0),
    (10_000.0,       100_000.0,   "$10k-$100k",   50_000.0),
    (100_000.0,      500_000.0,   "$100k-$500k",  250_000.0),
    (500_000.0,      1_000_000.0, "$500k-$1M",    750_000.0),
    (1_000_000.0,    5_000_000.0, "$1M-$5M",      2_500_000.0),
    (5_000_000.0,    10_000_000.0,"$5M-$10M",     7_500_000.0),
    (10_000_000.0,   float("inf"),"$10M+",        15_000_000.0),
]


# ---------------------------------------------------------------------------
# Salt + hashing helpers
# ---------------------------------------------------------------------------


def _resolve_salt(out_dir: Path) -> bytes:
    env = os.environ.get("VENDORA_REDACT_SALT")
    if env:
        return env.encode("utf-8")
    salt_file = out_dir / ".salt"
    if salt_file.exists():
        return salt_file.read_text(encoding="utf-8").strip().encode("utf-8")
    # Use a CSPRNG; salt secrecy is not critical (the original mapping is
    # discarded anyway) but it stops trivial dictionary attacks against the
    # vendor name space.
    new_salt = secrets.token_hex(16)
    out_dir.mkdir(parents=True, exist_ok=True)
    salt_file.write_text(new_salt, encoding="utf-8")
    print(f"[redact] generated new salt at {salt_file} (gitignored)")
    return new_salt.encode("utf-8")


def _hmac_hex(salt: bytes, value: str) -> str:
    return hmac.new(salt, value.encode("utf-8"), hashlib.sha256).hexdigest()


def make_hashers(salt: bytes):
    """Return (hash_name, hash_master_id) closures."""
    name_cache: dict[str, str] = {}
    mid_cache: dict[str, str] = {}

    def hash_name(value) -> str:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return ""
        s = str(value).strip()
        if not s:
            return ""
        if s in name_cache:
            return name_cache[s]
        token = "Vendor #" + _hmac_hex(salt, s.lower())[:8].upper()
        name_cache[s] = token
        return token

    def hash_master_id(value) -> str:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return ""
        s = str(value).strip()
        if not s:
            return ""
        if s in mid_cache:
            return mid_cache[s]
        token = "D" + _hmac_hex(salt, "mid:" + s)[:6].upper()
        mid_cache[s] = token
        return token

    return hash_name, hash_master_id, name_cache


# ---------------------------------------------------------------------------
# Bucket + date helpers
# ---------------------------------------------------------------------------


def bucket_amount(value) -> float:
    if value is None:
        return 0.0
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    if pd.isna(v):
        return 0.0
    sign = -1.0 if v < 0 else 1.0
    v_abs = abs(v)
    for lo, hi, _label, mid in SPEND_BUCKETS:
        if lo <= v_abs < hi:
            return sign * mid
    return sign * SPEND_BUCKETS[-1][3]


def bucket_label(value) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return ""
    if pd.isna(v):
        return ""
    v_abs = abs(v)
    for lo, hi, label, _mid in SPEND_BUCKETS:
        if lo <= v_abs < hi:
            return label
    return SPEND_BUCKETS[-1][2]


def round_month(value):
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        return pd.NaT
    return ts.normalize().replace(day=1)


# ---------------------------------------------------------------------------
# Free-text scrubbing: replace any occurrence of a known real vendor name
# inside rationales/reasons with the corresponding redacted token.
# ---------------------------------------------------------------------------


def make_text_scrubber(name_cache: dict[str, str]):
    """Return a function that rewrites known vendor names inside free text.

    Operates on the cache populated by ``hash_name``: we sort by length desc
    so that longer names get matched before shorter substrings of them.
    """

    def scrub(text) -> str:
        if text is None or (isinstance(text, float) and pd.isna(text)):
            return ""
        s = str(text)
        if not s:
            return ""
        # Sort longest-first to avoid partial overlaps.
        items = sorted(name_cache.items(), key=lambda kv: len(kv[0]), reverse=True)
        for original, token in items:
            if len(original) < 3:
                continue
            # Word-boundary on each end where applicable; vendor names contain
            # punctuation so we use a permissive escape instead of \b.
            pattern = re.compile(re.escape(original), re.IGNORECASE)
            s = pattern.sub(token, s)
        return s

    return scrub


# ---------------------------------------------------------------------------
# Sheet redactors
# ---------------------------------------------------------------------------


def redact_vendors(df: pd.DataFrame, hn, hm, scrub) -> pd.DataFrame:
    out = df.copy()
    if "Master_ID" in out.columns:
        out["Master_ID"] = out["Master_ID"].map(hm)
    if "Canonical_Name" in out.columns:
        out["Canonical_Name"] = out["Canonical_Name"].map(hn)
    if "Hierarchy_Parent" in out.columns:
        out["Hierarchy_Parent"] = out["Hierarchy_Parent"].map(hn)
    if "Contract_Value_USD" in out.columns:
        out["Contract_Value_USD"] = out["Contract_Value_USD"].map(bucket_amount)
    for col in ("Contract_Date", "Renewal_Date", "Termination_Date", "Last_Cyber_Review_Date"):
        if col in out.columns:
            out[col] = pd.to_datetime(out[col], errors="coerce").map(round_month)
    # Free-text columns may contain vendor names verbatim.
    for col in ("LLM_Rationale", "Rules_Reason", "Location"):
        if col in out.columns:
            out[col] = out[col].map(scrub)
    return out


def redact_identity(df: pd.DataFrame, hn, hm, scrub) -> pd.DataFrame:
    out = df.copy()
    if "Master_ID" in out.columns:
        out["Master_ID"] = out["Master_ID"].map(hm)
    if "Canonical_Name" in out.columns:
        out["Canonical_Name"] = out["Canonical_Name"].map(hn)
    if "Members" in out.columns:
        # "Members" is a join of source-name strings - run scrub which knows
        # all names already cached from Vendors / Mapping.
        out["Members"] = out["Members"].map(scrub)
    if "Rationale" in out.columns:
        out["Rationale"] = out["Rationale"].map(scrub)
    return out


def redact_hierarchy(df: pd.DataFrame, hn, hm, scrub) -> pd.DataFrame:
    out = df.copy()
    if "Master_ID" in out.columns:
        out["Master_ID"] = out["Master_ID"].map(hm)
    if "Canonical_Name" in out.columns:
        out["Canonical_Name"] = out["Canonical_Name"].map(hn)
    if "Parent" in out.columns:
        out["Parent"] = out["Parent"].map(hn)
    if "Rationale" in out.columns:
        out["Rationale"] = out["Rationale"].map(scrub)
    return out


def redact_completeness(df: pd.DataFrame, hn, hm) -> pd.DataFrame:
    out = df.copy()
    if "Master_ID" in out.columns:
        out["Master_ID"] = out["Master_ID"].map(hm)
    if "Canonical_Name" in out.columns:
        out["Canonical_Name"] = out["Canonical_Name"].map(hn)
    return out


def redact_scope_conflicts(df: pd.DataFrame, hn, hm) -> pd.DataFrame:
    return redact_completeness(df, hn, hm)


def redact_duplicate_tools(df: pd.DataFrame, scrub) -> pd.DataFrame:
    out = df.copy()
    if "Total_2025_Spend_USD" in out.columns:
        out["Total_2025_Spend_USD"] = out["Total_2025_Spend_USD"].map(bucket_amount)
    if "Vendors" in out.columns:
        out["Vendors"] = out["Vendors"].map(scrub)
    return out


def redact_benchmark(df: pd.DataFrame, hn, hm) -> pd.DataFrame:
    out = df.copy()
    if "Master_ID" in out.columns:
        out["Master_ID"] = out["Master_ID"].map(hm)
    if "Canonical_Name" in out.columns:
        out["Canonical_Name"] = out["Canonical_Name"].map(hn)
    return out


# ---- Inventory sheets the Evidence pane reads -----------------------------


COUPA_DROP = {
    "Item",
    "Desc.",
    "Description",
    "Requester email",
    "Invoice Approver",
    "Link to PR in Coupa",
    "Link to PO in Coupa",
    "Zip PR#",
    "PR #",
    "PO #",
    "PO Line #",
    "Project",
    "Project #",
    "Top Expense",
    "Account Name",
    "Fixed Asset Posting Group",
    "Qty",
    "Price",
    "Supplier #",
    "Cost Center #",
    "Business Line #",
    "Cost Center Name",
    "Business Line Name",
    "Team Name",
    "TEAM #",
    "Dept.",
    "Entity Name",
    "GL Acct #",
    "PR Status",
    "PO Status",
    "Currency",
    "PO amount in LC",
    "Invoiced Amount LC",
    "Uninvoiced Amount in LC",
}

COUPA_AMOUNT_COLS = ["PO Amount in $", "Invoiced Amount $", "Uninvoiced Amount in $"]


def redact_coupa(df: pd.DataFrame, hn, hm) -> pd.DataFrame:
    out = df.copy()
    out.columns = [str(c).strip() for c in out.columns]
    drop = [c for c in out.columns if c in COUPA_DROP]
    out = out.drop(columns=drop, errors="ignore")
    if "Supplier Name" in out.columns:
        out["Supplier Name"] = out["Supplier Name"].map(hn)
    if "Master_ID" in out.columns:
        out["Master_ID"] = out["Master_ID"].map(hm)
    for col in COUPA_AMOUNT_COLS:
        if col in out.columns:
            out[col] = out[col].map(bucket_amount)
    for col in ("PO Created Date", "Services Start Date", "Services End Date"):
        if col in out.columns:
            out[col] = pd.to_datetime(out[col], errors="coerce").map(round_month)
    # Cap to top 1500 rows so the demo workbook stays small.
    if len(out) > 1500:
        out = out.head(1500)
    return out


BC_KEEP = ["Document_No", "Vendor_Name", "Posting_Date", "Amount", "Master_ID", "Source"]


def redact_bc(df: pd.DataFrame, hn, hm) -> pd.DataFrame:
    out = df.copy()
    out.columns = [str(c).strip() for c in out.columns]
    keep = [c for c in BC_KEEP if c in out.columns]
    out = out[keep].copy()
    if "Vendor_Name" in out.columns:
        out["Vendor_Name"] = out["Vendor_Name"].map(hn)
    if "Master_ID" in out.columns:
        out["Master_ID"] = out["Master_ID"].map(hm)
    if "Amount" in out.columns:
        out["Amount"] = out["Amount"].map(bucket_amount)
    if "Posting_Date" in out.columns:
        out["Posting_Date"] = pd.to_datetime(out["Posting_Date"], errors="coerce").map(round_month)
    if "Document_No" in out.columns:
        out["Document_No"] = out["Document_No"].map(
            lambda v: f"DOC-{abs(hash(str(v))) % 10_000_000:07d}" if pd.notna(v) else v
        )
    if len(out) > 3000:
        out = out.head(3000)
    return out


def redact_tiering_form(df: pd.DataFrame, hn, hm) -> pd.DataFrame:
    """Drop free-text PII columns; keep structured tier signals only."""
    out = df.copy()
    out.columns = [str(c).strip() for c in out.columns]
    if out.columns[0] in ("Unnamed: 0", "Stephanie Paciulla"):
        out = out.rename(columns={out.columns[0]: "Master_ID"})
    drop = [
        c for c in out.columns
        if c in {"Description of Service", "Description of Impact", "Reason for Tier"}
    ]
    out = out.drop(columns=drop, errors="ignore")
    if "Master_ID" in out.columns:
        out["Master_ID"] = out["Master_ID"].map(hm)
    if "Vendor ID" in out.columns:
        out["Vendor ID"] = out["Vendor ID"].map(hm)
    if "Vendor Name" in out.columns:
        out["Vendor Name"] = out["Vendor Name"].map(hn)
    return out


def redact_mapping(df: pd.DataFrame, hn, hm) -> pd.DataFrame:
    out = df.copy()
    out.columns = [str(c).strip() for c in out.columns]
    drop = [c for c in out.columns if str(c).startswith("Unnamed:")]
    drop += [c for c in out.columns if c.lower().startswith("vendors to be added")]
    out = out.drop(columns=drop, errors="ignore")
    if "Master_ID" in out.columns:
        out["Master_ID"] = out["Master_ID"].map(hm)
    if "Vendor_Name_Raw" in out.columns:
        out["Vendor_Name_Raw"] = out["Vendor_Name_Raw"].map(hn)
    if "Master_Vendor_Name" in out.columns:
        out["Master_Vendor_Name"] = out["Master_Vendor_Name"].map(hn)
    if "System_ID" in out.columns:
        out["System_ID"] = out["System_ID"].map(
            lambda v: f"SYS-{abs(hash(str(v))) % 1_000_000:06d}" if pd.notna(v) else v
        )
    return out


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", default="out/candidates.xlsx")
    parser.add_argument(
        "--inventory",
        default="../../Source Materials/Vendor Inventory_March 2026.xlsx",
    )
    parser.add_argument("--out", default="demo")
    args = parser.parse_args()

    cand_path = Path(args.candidates)
    inv_path = Path(args.inventory)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not cand_path.exists():
        print(f"[redact] missing candidates file: {cand_path}", file=sys.stderr)
        return 1
    if not inv_path.exists():
        print(f"[redact] missing inventory file: {inv_path}", file=sys.stderr)
        return 1

    salt = _resolve_salt(out_dir)
    hn, hm, name_cache = make_hashers(salt)

    # Pre-warm the name cache from Vendors + Mapping so the scrubber sees the
    # full vendor universe before it processes free-text fields.
    cand_xl = pd.ExcelFile(cand_path)
    if "Vendors" in cand_xl.sheet_names:
        v0 = pd.read_excel(cand_xl, "Vendors")
        for col in ("Canonical_Name", "Hierarchy_Parent"):
            if col in v0.columns:
                v0[col].dropna().astype(str).map(hn)

    inv_xl = pd.ExcelFile(inv_path)
    if "Mapping" in inv_xl.sheet_names:
        m0 = pd.read_excel(inv_xl, "Mapping")
        m0.columns = [str(c).strip() for c in m0.columns]
        for col in ("Vendor_Name_Raw", "Master_Vendor_Name"):
            if col in m0.columns:
                m0[col].dropna().astype(str).map(hn)
    if "Coupa Latest Extraction" in inv_xl.sheet_names:
        c0 = pd.read_excel(inv_xl, "Coupa Latest Extraction")
        c0.columns = [str(c).strip() for c in c0.columns]
        if "Supplier Name" in c0.columns:
            c0["Supplier Name"].dropna().astype(str).map(hn)
    if "BC Latest Extraction" in inv_xl.sheet_names:
        b0 = pd.read_excel(inv_xl, "BC Latest Extraction")
        b0.columns = [str(c).strip() for c in b0.columns]
        if "Vendor_Name" in b0.columns:
            b0["Vendor_Name"].dropna().astype(str).map(hn)

    scrub = make_text_scrubber(name_cache)

    # ---- candidates.xlsx ----
    out_cand = out_dir / "candidates.xlsx"
    print(f"[redact] writing {out_cand}")
    with pd.ExcelWriter(out_cand, engine="openpyxl") as w:
        for sheet in cand_xl.sheet_names:
            df = pd.read_excel(cand_xl, sheet)
            if sheet == "Vendors":
                df = redact_vendors(df, hn, hm, scrub)
            elif sheet == "IdentityClusters":
                df = redact_identity(df, hn, hm, scrub)
            elif sheet == "Hierarchy":
                df = redact_hierarchy(df, hn, hm, scrub)
            elif sheet == "Completeness Gaps":
                df = redact_completeness(df, hn, hm)
            elif sheet == "Scope Conflicts":
                df = redact_scope_conflicts(df, hn, hm)
            elif sheet == "Duplicate Tools":
                df = redact_duplicate_tools(df, scrub)
            elif sheet == "Benchmark":
                df = redact_benchmark(df, hn, hm)
            # Confusion Matrix and Unmapped have no PII -> passthrough.
            df.to_excel(w, sheet_name=sheet, index=False)

    # ---- inventory.xlsx (only the four sheets the Evidence pane reads) ----
    out_inv = out_dir / "inventory.xlsx"
    print(f"[redact] writing {out_inv}")
    with pd.ExcelWriter(out_inv, engine="openpyxl") as w:
        if "Coupa Latest Extraction" in inv_xl.sheet_names:
            df = pd.read_excel(inv_xl, "Coupa Latest Extraction")
            redact_coupa(df, hn, hm).to_excel(w, sheet_name="Coupa Latest Extraction", index=False)
        if "BC Latest Extraction" in inv_xl.sheet_names:
            df = pd.read_excel(inv_xl, "BC Latest Extraction")
            redact_bc(df, hn, hm).to_excel(w, sheet_name="BC Latest Extraction", index=False)
        if "Tiering_Form" in inv_xl.sheet_names:
            df = pd.read_excel(inv_xl, "Tiering_Form", header=1)
            tf = redact_tiering_form(df, hn, hm)
            # Preserve the original layout: streamlit_app reads this sheet with
            # header=1, expecting a leading section-title row. We write an empty
            # preface row so the load path stays identical to production.
            tf.to_excel(w, sheet_name="Tiering_Form", index=False, startrow=1)
        if "Mapping" in inv_xl.sheet_names:
            df = pd.read_excel(inv_xl, "Mapping")
            redact_mapping(df, hn, hm).to_excel(w, sheet_name="Mapping", index=False)

    print(f"[redact] done. {len(name_cache)} unique vendor names hashed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
