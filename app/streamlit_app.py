"""Streamlit review UI for Vendora (UX redesign).

Pages:
- Dashboard      progress + KPIs + top spend + duplicate tools
- Review queue   two-pane: decision card | evidence (one-click approve)
- Issues         mapping debt / scope conflicts / unmapped categories
- Export         4-sheet classified.xlsx
- History        decision audit log with filters

Defaults are tuned for a TPRM lead spot-check; "Advanced" toggle reveals the
analyst-grade view (3 separate tier cards, raw scores, full LLM rationale).

Run via `vc app` (the CLI sets up sys.path and forwards `--candidates`,
`--reviews`, `--inventory`, `--supporting` to this script).
"""

from __future__ import annotations

import argparse
import hmac
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

import pandas as pd
import streamlit as st

# Make sibling `ui_helpers.py` importable and the `vendor_classifier` package importable.
APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
SRC = ROOT / "src"
for p in (str(APP_DIR), str(SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

# App branding: bundled with the app so it works regardless of CWD.
APP_ICON_PATH = APP_DIR / "assets" / "pandora-box-icon.png"

from vendor_classifier.persistence.review_store import (  # noqa: E402
    JsonlReviewStore,
    ReviewDecision,
)
from theme import apply_theme, render_footer  # noqa: E402
from ui_helpers import (  # noqa: E402
    KEYBOARD_HELP_HTML,
    chart_dora_share,
    chart_renewal_calendar,
    chart_spend_by_category,
    chart_spend_by_tier,
    chart_spend_pareto,
    date_column,
    fmt_money,
    fmt_percent,
    fmt_str,
    inject_keyboard_shortcuts,
    kpi_tiles,
    money_column,
    status_chip,
    tier_chip,
    tier_column,
)

PAGES = ["Dashboard", "Review queue", "Issues", "Export", "History"]
DECISION_LABELS = {
    "pending": "Pending",
    "approve": "Approved",
    "edit": "Disagreed",
    "reject": "Rejected",
}


# --------------------------------------------------------------------------
# Args + data loaders
# --------------------------------------------------------------------------


def _check_password() -> bool:
    """Block the app behind a shared-secret password gate.

    The expected password is read from ``st.secrets["APP_PASSWORD"]``. If no
    such secret is configured the gate is disabled, so local development with
    ``streamlit run`` keeps working without a password.

    Comparison is constant-time. The entered value is cleared from session
    state on a correct match so it does not linger across reruns.
    """
    try:
        expected = st.secrets["APP_PASSWORD"]
    except (KeyError, FileNotFoundError, Exception):  # noqa: BLE001
        return True
    if not expected:
        return True
    if st.session_state.get("password_ok") is True:
        return True

    def _on_submit() -> None:
        entered = st.session_state.get("_password_input", "")
        if hmac.compare_digest(
            entered.encode("utf-8"), str(expected).encode("utf-8")
        ):
            st.session_state["password_ok"] = True
            st.session_state["_password_input"] = ""
        else:
            st.session_state["password_ok"] = False

    st.markdown("### Vendora")
    st.caption("Enter the access password to continue.")
    st.text_input(
        "Password",
        type="password",
        key="_password_input",
        on_change=_on_submit,
        label_visibility="collapsed",
    )
    if st.session_state.get("password_ok") is False:
        st.error("Incorrect password.")
    return False


def _is_demo_mode() -> bool:
    """Whether to load redacted demo data instead of the real inventory.

    Triggered by the ``VENDORA_DEMO_MODE`` env var (set on Streamlit Cloud) or
    a matching key in ``st.secrets``. Both keep the toggle out of the codebase.
    """
    if os.environ.get("VENDORA_DEMO_MODE", "").strip().lower() in {"1", "true", "yes"}:
        return True
    try:
        return bool(st.secrets.get("VENDORA_DEMO_MODE", False))
    except Exception:
        return False


def _parse_args() -> argparse.Namespace:
    demo = _is_demo_mode()
    default_candidates = "demo/candidates.xlsx" if demo else "out/candidates.xlsx"
    default_inventory = (
        "demo/inventory.xlsx" if demo
        else "Source Materials/Vendor Inventory_March 2026.xlsx"
    )
    default_reviews = "demo/reviews.jsonl" if demo else "out/reviews.jsonl"

    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", default=default_candidates)
    parser.add_argument("--reviews", default=default_reviews)
    parser.add_argument(
        "--inventory",
        default=default_inventory,
        help="Source inventory xlsx for evidence (Coupa / BC / Tiering_Form).",
    )
    parser.add_argument(
        "--supporting",
        default="Source Materials/Supporting Data for AI Initiative.xlsx",
        help="Supporting Data xlsx (currently informational only in the UI).",
    )
    extra = sys.argv[1:]
    if "--" in extra:
        i = extra.index("--")
        extra = extra[i + 1 :]
    args, _ = parser.parse_known_args(extra)
    return args


@st.cache_data(show_spinner=False)
def load_sheets(path: str) -> dict[str, pd.DataFrame]:
    if not Path(path).exists():
        return {}
    xl = pd.ExcelFile(path)
    return {s: pd.read_excel(xl, s) for s in xl.sheet_names}


@st.cache_data(show_spinner=False)
def load_source(inventory: str) -> dict[str, pd.DataFrame]:
    """Load the source-data sheets used by the Evidence pane.

    Returns a dict with keys: coupa, bc, tiering_form, mapping.
    Missing sheets / files yield empty frames so callers can be unconditional.
    """
    out: dict[str, pd.DataFrame] = {
        "coupa": pd.DataFrame(),
        "bc": pd.DataFrame(),
        "tiering_form": pd.DataFrame(),
        "mapping": pd.DataFrame(),
    }
    p = Path(inventory)
    if not p.exists():
        return out
    try:
        xl = pd.ExcelFile(p)
        names = set(xl.sheet_names)
        if "Coupa Latest Extraction" in names:
            df = pd.read_excel(xl, "Coupa Latest Extraction")
            df.columns = [str(c).strip() for c in df.columns]
            if "Master_ID" in df.columns:
                df["Master_ID"] = df["Master_ID"].astype(str).str.strip()
            out["coupa"] = df
        if "BC Latest Extraction" in names:
            df = pd.read_excel(xl, "BC Latest Extraction")
            df.columns = [str(c).strip() for c in df.columns]
            if "Master_ID" in df.columns:
                df["Master_ID"] = df["Master_ID"].astype(str).str.strip()
            if "Posting_Date" in df.columns:
                df["Posting_Date"] = pd.to_datetime(df["Posting_Date"], errors="coerce")
            out["bc"] = df
        if "Tiering_Form" in names:
            tf = pd.read_excel(xl, "Tiering_Form", header=1)
            tf.columns = [str(c).strip() for c in tf.columns]
            if tf.columns[0] in ("Unnamed: 0", "Stephanie Paciulla"):
                tf = tf.rename(columns={tf.columns[0]: "Master_ID"})
            if "Master_ID" in tf.columns:
                tf["Master_ID"] = tf["Master_ID"].astype(str).str.strip()
            out["tiering_form"] = tf
        if "Mapping" in names:
            m = pd.read_excel(xl, "Mapping")
            m.columns = [str(c).strip() for c in m.columns]
            if "Master_ID" in m.columns:
                m["Master_ID"] = m["Master_ID"].astype(str).str.strip()
            out["mapping"] = m
    except Exception as exc:  # surface but don't crash
        st.sidebar.warning(f"Could not load source xlsx: {exc}")
    return out


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _priority_score(row: pd.Series) -> float:
    val = row.get("Contract_Value_USD")
    conf = row.get("LLM_Confidence")
    try:
        val = 0.0 if val is None or (isinstance(val, float) and pd.isna(val)) else float(val)
    except (TypeError, ValueError):
        val = 0.0
    try:
        conf = 0.5 if conf is None or (isinstance(conf, float) and pd.isna(conf)) else float(conf)
    except (TypeError, ValueError):
        conf = 0.5
    return val * (1.0 - conf)


def _proposed_tier(row: pd.Series) -> int:
    p = row.get("Final_Proposal")
    try:
        if p is None or (isinstance(p, float) and pd.isna(p)):
            return 3
        return int(p)
    except (TypeError, ValueError):
        return 3


def _ensure_session_defaults() -> None:
    st.session_state.setdefault("page", "Dashboard")
    st.session_state.setdefault("review_idx", 0)
    st.session_state.setdefault("reviewer", "")
    st.session_state.setdefault("advanced_mode", False)
    st.session_state.setdefault("tier_filter", [1, 2, 3, 4])
    st.session_state.setdefault("only_low_conf", False)
    st.session_state.setdefault("status_filter", ["pending"])
    st.session_state.setdefault("vendor_search", "")
    st.session_state.setdefault("sort_choice", "Spend × uncertainty")
    st.session_state.setdefault("disagree_open", False)
    st.session_state.setdefault("issues_section", None)
    st.session_state.setdefault("target_master_id", None)


def _navigate(page: str, *, master_id: str | None = None) -> None:
    """Switch the sidebar page (and optionally pin a vendor) on next rerun."""
    st.session_state.page = page
    if master_id is not None:
        st.session_state.target_master_id = str(master_id)
    st.rerun()


def _empty_state_no_candidates(candidates_path: Path) -> None:
    with st.container(border=True):
        st.subheader("No data yet - run the pipeline first")
        st.write(
            "The UI reads `out/candidates.xlsx`, which is produced by the "
            "vendor classifier pipeline."
        )
        st.code("vc run", language="bash")
        st.caption(f"Looking for: `{candidates_path}`")
        if st.button("Refresh", help="Re-check the file once `vc run` finishes."):
            load_sheets.clear()
            st.rerun()


# --------------------------------------------------------------------------
# Page: Dashboard
# --------------------------------------------------------------------------


def page_dashboard(
    sheets: dict[str, pd.DataFrame],
    reviews_path: Path,
    candidates_path: Path,
) -> None:
    st.title("Vendora")
    if "Vendors" not in sheets:
        _empty_state_no_candidates(candidates_path)
        return

    v = sheets["Vendors"].copy()
    store = JsonlReviewStore(reviews_path)
    latest = store.latest_by_master_id()
    v["_decision"] = v["Master_ID"].map(
        lambda m: latest[m].decision if m in latest else "pending"
    )

    # KPI tiles.
    kpi_tiles(
        [
            ("Vendors", int(len(v)), "Rows in the curated demo set"),
            (
                "Mapping debt + intake gaps",
                len(sheets.get("Completeness Gaps", pd.DataFrame())),
                "Vendors active in spend systems but missing intake / Master Sheet rows.",
            ),
            (
                "Scope conflicts",
                len(sheets.get("Scope Conflicts", pd.DataFrame())),
                "Conflicts between DORA / OSP flags and what the data implies.",
            ),
            (
                "Duplicate-tool clusters",
                len(sheets.get("Duplicate Tools", pd.DataFrame())),
                "Multiple vendors covering the same canonical category.",
            ),
        ]
    )

    st.divider()

    # Risk & spend - five graphs that answer "where's the money / risk".
    st.subheader("Risk & spend")
    _render_risk_and_spend(v)

    st.divider()

    # Side-by-side cards.
    left, right = st.columns(2)
    with left:
        with st.container(border=True):
            st.subheader("Top 10 vendors by spend")
            if "Contract_Value_USD" in v.columns:
                top = v.nlargest(10, "Contract_Value_USD")[
                    ["Master_ID", "Canonical_Name", "Category", "Final_Proposal", "Contract_Value_USD", "_decision"]
                ].copy()
                top["_decision"] = top["_decision"].map(DECISION_LABELS).fillna(top["_decision"])
                st.dataframe(
                    top.rename(columns={"_decision": "Status"}),
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Contract_Value_USD": money_column("Spend (USD)"),
                        "Final_Proposal": tier_column("Proposed"),
                    },
                )
            else:
                st.info("No Contract_Value_USD column in this run.")
    with right:
        with st.container(border=True):
            st.subheader("Top duplicate-tool clusters")
            dup = sheets.get("Duplicate Tools", pd.DataFrame())
            if dup.empty:
                st.success("No duplicate-tool clusters detected.")
            else:
                st.dataframe(
                    dup.head(10),
                    use_container_width=True,
                    hide_index=True,
                )

# --------------------------------------------------------------------------
# Dashboard helpers: Risk & spend section
# --------------------------------------------------------------------------


def _chart_card(
    title: str,
    caption: str,
    chart,
    *,
    empty_msg: str,
) -> None:
    """Render one chart inside a bordered container; show a friendly fallback when empty."""
    with st.container(border=True):
        st.markdown(f"**{title}**")
        st.caption(caption)
        if chart is None:
            st.info(empty_msg)
        else:
            st.altair_chart(chart, use_container_width=True)


def _render_risk_and_spend(vendors: pd.DataFrame) -> None:
    r1c1, r1c2 = st.columns(2)
    with r1c1:
        _chart_card(
            "Spend by tier",
            "Where the dollars sit across the tier ladder.",
            chart_spend_by_tier(vendors),
            empty_msg="No tier-tagged spend on file.",
        )
    with r1c2:
        _chart_card(
            "Top categories by spend",
            "The 10 buckets that absorb most of the budget.",
            chart_spend_by_category(vendors, top_n=10),
            empty_msg="No category-tagged spend on file.",
        )

    r2c1, r2c2 = st.columns(2)
    with r2c1:
        _chart_card(
            "Spend Pareto",
            "How much of total spend comes from the top vendors.",
            chart_spend_pareto(vendors),
            empty_msg="No Contract_Value_USD on file.",
        )
    with r2c2:
        _chart_card(
            "DORA ICT spend share",
            "Regulatory lens: ICT in scope vs the rest.",
            chart_dora_share(vendors),
            empty_msg="No DORA ICT flag set on the demo set.",
        )

    _chart_card(
        "Renewal calendar (next 12 months)",
        "Spend up for renewal each month - schedule reviews ahead of expiry.",
        chart_renewal_calendar(vendors),
        empty_msg="No renewals on file in the next 12 months.",
    )


# --------------------------------------------------------------------------
# Page: Review queue (two-pane)
# --------------------------------------------------------------------------


def _vendor_evidence_tabs(
    row: pd.Series,
    sheets: dict[str, pd.DataFrame],
    source: dict[str, pd.DataFrame],
) -> None:
    master_id = str(row["Master_ID"])
    spend_tab, identity_tab, profile_tab, form_tab = st.tabs(
        ["Spend", "Identity", "Profile", "Form"]
    )

    with spend_tab:
        coupa = source.get("coupa", pd.DataFrame())
        bc = source.get("bc", pd.DataFrame())
        st.markdown(
            f"**2025 contract value:** {fmt_money(row.get('Contract_Value_USD'))}"
        )
        if not coupa.empty and "Master_ID" in coupa.columns:
            mine = coupa[coupa["Master_ID"].astype(str) == master_id].copy()
            amount_col = (
                "PO Amount in $"
                if "PO Amount in $" in mine.columns
                else next((c for c in mine.columns if "amount" in c.lower()), None)
            )
            if amount_col is not None and not mine.empty:
                mine = mine.sort_values(amount_col, ascending=False).head(5)
                st.caption(f"Top {len(mine)} Coupa lines")
                show_cols = [
                    c
                    for c in [
                        "PO Number",
                        "PO Created Date",
                        "Description",
                        "Commodity",
                        "Currency",
                        amount_col,
                    ]
                    if c in mine.columns
                ]
                cfg: dict = {}
                if amount_col in show_cols:
                    cfg[amount_col] = money_column(amount_col)
                if "PO Created Date" in show_cols:
                    cfg["PO Created Date"] = date_column("PO Created Date")
                st.dataframe(
                    mine[show_cols],
                    use_container_width=True,
                    hide_index=True,
                    column_config=cfg,
                )
            else:
                st.info("No Coupa POs on file for this vendor.")
        else:
            st.caption("Coupa source not available; showing aggregated value only.")

        if not bc.empty and "Master_ID" in bc.columns:
            mine_bc = bc[bc["Master_ID"].astype(str) == master_id]
            if "Posting_Date" in mine_bc.columns and not mine_bc.empty:
                cutoff = datetime.utcnow() - timedelta(days=365)
                recent = mine_bc[mine_bc["Posting_Date"] >= cutoff]
                st.caption(
                    f"BC postings: **{len(mine_bc)}** total, "
                    f"**{len(recent)}** in the last 12 months."
                )
            elif not mine_bc.empty:
                st.caption(f"BC postings: **{len(mine_bc)}** total.")

    with identity_tab:
        clusters = sheets.get("IdentityClusters", pd.DataFrame())
        if not clusters.empty and "Master_ID" in clusters.columns:
            mine = clusters[clusters["Master_ID"].astype(str) == master_id]
            if not mine.empty:
                cluster_row = mine.iloc[0]
                st.markdown(
                    f"**Source rows:** {cluster_row.get('Source_Rows', '-')} · "
                    f"**Fuzzy score:** {cluster_row.get('Fuzzy_Score', '-')}"
                )
                members = str(cluster_row.get("Members") or "")
                if members:
                    rows = []
                    for chunk in members.split("|"):
                        chunk = chunk.strip()
                        if not chunk:
                            continue
                        if ":" in chunk:
                            sys_, raw = chunk.split(":", 1)
                            rows.append({"System": sys_.strip(), "Raw name": raw.strip()})
                        else:
                            rows.append({"System": "", "Raw name": chunk})
                    if rows:
                        st.dataframe(
                            pd.DataFrame(rows),
                            use_container_width=True,
                            hide_index=True,
                        )
                if cluster_row.get("Rationale"):
                    st.caption(str(cluster_row["Rationale"]))
            else:
                st.info("No identity cluster row for this Master_ID.")
        else:
            st.info("IdentityClusters sheet missing; rerun the pipeline.")

    with profile_tab:
        pairs: list[tuple[str, str]] = [
            ("Category", fmt_str(row.get("Category"))),
            ("Category source", fmt_str(row.get("Category_Source"))),
            ("Location", fmt_str(row.get("Location"))),
            ("Contract date", fmt_str(row.get("Contract_Date"))),
            ("Renewal date", fmt_str(row.get("Renewal_Date"))),
            ("Termination date", fmt_str(row.get("Termination_Date"))),
            ("Regulatory exposure", fmt_str(row.get("Regulatory_Exposure"))),
            ("Criticality", fmt_str(row.get("Criticality"))),
            ("DORA ICT", fmt_str(row.get("DORA_ICT"))),
            ("Reseller", fmt_str(row.get("Reseller"))),
            ("OSP", fmt_str(row.get("OSP"))),
            ("Risk score", fmt_str(row.get("Risk_Score"))),
            ("In Panorays DD", fmt_str(row.get("In_Panorays_DD"))),
            ("In Panorays Cyber", fmt_str(row.get("In_Panorays_Cyber"))),
            ("Last cyber review", fmt_str(row.get("Last_Cyber_Review_Date"))),
            ("In scope", fmt_str(row.get("In_Scope"))),
        ]
        col_a, col_b = st.columns(2)
        half = (len(pairs) + 1) // 2
        for label, value in pairs[:half]:
            col_a.markdown(f"**{label}** &nbsp; {value}", unsafe_allow_html=True)
        for label, value in pairs[half:]:
            col_b.markdown(f"**{label}** &nbsp; {value}", unsafe_allow_html=True)

    with form_tab:
        tf = source.get("tiering_form", pd.DataFrame())
        if tf.empty or "Master_ID" not in tf.columns:
            st.info("No questionnaire on file for this vendor.")
            return
        mine = tf[tf["Master_ID"].astype(str) == master_id]
        if mine.empty:
            st.info("No questionnaire on file for this vendor.")
            return
        record = mine.iloc[0]
        rendered = 0
        for col in mine.columns:
            if col in ("Master_ID",):
                continue
            val = record[col]
            if val is None or (isinstance(val, float) and pd.isna(val)):
                continue
            sv = str(val).strip()
            if not sv or sv.lower() == "nan":
                continue
            st.markdown(f"**{col}** &nbsp; {sv}", unsafe_allow_html=True)
            rendered += 1
        if rendered == 0:
            st.info("Questionnaire row exists but is empty.")


def _decision_card(
    row: pd.Series,
    *,
    proposed: int,
    store: JsonlReviewStore,
    decision_status: str,
    on_save: Callable[..., None],
    advanced: bool,
) -> None:
    low_conf = bool(row.get("Low_Confidence"))
    chip_html = tier_chip(proposed)

    with st.container(border=True):
        # Header: name + tier chip + status.
        head_cols = st.columns([5, 2])
        with head_cols[0]:
            st.markdown(f"### {fmt_str(row.get('Canonical_Name'))}")
            st.caption(f"`{row['Master_ID']}` · {fmt_str(row.get('Category'))}")
        with head_cols[1]:
            st.markdown(
                f"<div style='text-align:right;'>{chip_html}</div>",
                unsafe_allow_html=True,
            )
            if low_conf:
                st.markdown(
                    "<div style='text-align:right;margin-top:4px;'>"
                    f"{status_chip('Needs your judgment', kind='warn')}"
                    "</div>",
                    unsafe_allow_html=True,
                )
            existing = DECISION_LABELS.get(decision_status, decision_status)
            if decision_status != "pending":
                st.markdown(
                    f"<div style='text-align:right;margin-top:4px;'>"
                    f"{status_chip(existing, kind='good' if decision_status == 'approve' else 'muted')}"
                    "</div>",
                    unsafe_allow_html=True,
                )

        # One-liner reason - the LLM rationale, single sentence.
        rationale = fmt_str(row.get("LLM_Rationale"), blank="")
        if rationale:
            first = rationale.split(".")[0].strip()
            if first:
                st.write(first + ("." if not first.endswith(".") else ""))

        st.markdown("&nbsp;", unsafe_allow_html=True)

        # Primary action - one-click approve at the proposed tier.
        approve_btn = st.button(
            f"Approve as Tier {proposed}",
            type="primary",
            use_container_width=True,
            key=f"approve_{row['Master_ID']}",
        )

        # Secondary actions
        action_cols = st.columns(2)
        with action_cols[0]:
            if st.button(
                "Disagree",
                use_container_width=True,
                key=f"disagree_toggle_{row['Master_ID']}",
            ):
                st.session_state.disagree_open = not st.session_state.disagree_open
        with action_cols[1]:
            skip_btn = st.button(
                "Skip", use_container_width=True, key=f"skip_{row['Master_ID']}"
            )

        if approve_btn:
            on_save(decision="approve", final_tier=proposed, notes="")
        elif skip_btn:
            on_save(decision="skip")

        if st.session_state.disagree_open:
            with st.container(border=True):
                st.caption("Pick the correct tier and add a note for the audit trail.")
                tier_choice = st.radio(
                    "Final tier",
                    options=[1, 2, 3, 4],
                    index=[1, 2, 3, 4].index(proposed),
                    horizontal=True,
                    key=f"tier_choice_{row['Master_ID']}",
                )
                notes = st.text_area(
                    "Notes (visible in History)",
                    key=f"notes_{row['Master_ID']}",
                    height=80,
                )
                save_cols = st.columns(2)
                if save_cols[0].button(
                    "Save decision",
                    type="primary",
                    use_container_width=True,
                    key=f"save_disagree_{row['Master_ID']}",
                ):
                    decision = "approve" if int(tier_choice) == proposed else "edit"
                    on_save(
                        decision=decision,
                        final_tier=int(tier_choice),
                        notes=notes,
                    )
                if save_cols[1].button(
                    "Reject as out-of-scope",
                    use_container_width=True,
                    key=f"reject_{row['Master_ID']}",
                ):
                    on_save(decision="reject", final_tier=None, notes=notes)

    # Advanced view - the old 3-card breakdown, full rationale, hierarchy details.
    if advanced:
        with st.container(border=True):
            st.caption("Advanced view")
            c1, c2, c3 = st.columns(3)
            c1.metric("Bulk", str(row.get("Bulk_Tier", "-")))
            c2.metric("Rules", str(row.get("Rules_Tier", "-")))
            llm_conf = row.get("LLM_Confidence")
            c3.metric(
                "LLM",
                str(row.get("LLM_Tier", "-")),
                delta=fmt_percent(llm_conf) if llm_conf is not None else None,
            )
            st.write(f"**Identity score:** {row.get('Identity_Score', '-')}")
            st.write(f"**Reseller (LLM):** {row.get('Is_Reseller_LLM', '-')}")
            st.write(f"**Hierarchy parent:** {row.get('Hierarchy_Parent', '-')}")
            with st.expander("Full LLM rationale", expanded=False):
                st.write(fmt_str(row.get("LLM_Rationale"), blank="(none)"))
                st.caption(f"Rules said: {fmt_str(row.get('Rules_Reason'))}")


def page_review_queue(
    sheets: dict[str, pd.DataFrame],
    source: dict[str, pd.DataFrame],
    reviews_path: Path,
    candidates_path: Path,
) -> None:
    if "Vendors" not in sheets:
        _empty_state_no_candidates(candidates_path)
        return

    v = sheets["Vendors"].copy()
    store = JsonlReviewStore(reviews_path)
    latest = store.latest_by_master_id()
    v["_decision"] = v["Master_ID"].map(
        lambda m: latest[m].decision if m in latest else "pending"
    )
    v["_priority"] = v.apply(_priority_score, axis=1)

    # Filters from session state.
    df = v.copy()
    if st.session_state.only_low_conf and "Low_Confidence" in df.columns:
        df = df[df["Low_Confidence"].fillna(False).astype(bool)]
    if st.session_state.tier_filter and "Final_Proposal" in df.columns:
        df = df[df["Final_Proposal"].isin(st.session_state.tier_filter)]
    if st.session_state.status_filter:
        df = df[df["_decision"].isin(st.session_state.status_filter)]
    if st.session_state.vendor_search:
        q = st.session_state.vendor_search.strip().lower()
        if q:
            df = df[
                df["Canonical_Name"].astype(str).str.lower().str.contains(q)
                | df["Master_ID"].astype(str).str.lower().str.contains(q)
            ]

    # Sort.
    sort_choice = st.session_state.sort_choice
    if sort_choice == "Spend × uncertainty":
        df = df.sort_values("_priority", ascending=False, na_position="last")
    elif sort_choice == "Spend desc":
        df = df.sort_values("Contract_Value_USD", ascending=False, na_position="last")
    elif sort_choice == "Confidence asc":
        df = df.sort_values("LLM_Confidence", ascending=True, na_position="first")
    else:
        df = df.sort_values("Master_ID", ascending=True)
    df = df.reset_index(drop=True)

    # Deep-link target.
    if st.session_state.target_master_id:
        target = str(st.session_state.target_master_id)
        match = df.index[df["Master_ID"].astype(str) == target].tolist()
        if match:
            st.session_state.review_idx = int(match[0])
        st.session_state.target_master_id = None

    if df.empty:
        st.title("Review queue")
        with st.container(border=True):
            st.subheader("Nothing matches your filters")
            st.write(
                "Loosen the tier filter, clear the search box, or untick "
                "**Only low-confidence** to see more vendors."
            )
        return

    total = len(df)
    st.session_state.review_idx = max(0, min(st.session_state.review_idx, total - 1))
    idx = st.session_state.review_idx
    row = df.iloc[idx]
    proposed = _proposed_tier(row)
    decision_status = str(row.get("_decision", "pending"))

    # Header: progress + nav.
    nav_cols = st.columns([3, 2, 1, 1])
    spend_so_far = float(df["Contract_Value_USD"].iloc[: idx + 1].fillna(0).sum())
    spend_total = float(df["Contract_Value_USD"].fillna(0).sum())
    with nav_cols[0]:
        st.title("Review queue")
        st.caption(
            f"Vendor **{idx + 1} / {total}** · "
            f"{fmt_money(spend_so_far)} of {fmt_money(spend_total)} reviewed-priority"
        )
    with nav_cols[1]:
        st.progress(min(1.0, (idx + 1) / total))
    with nav_cols[2]:
        if st.button("Prev", key="nav_prev", use_container_width=True):
            st.session_state.review_idx = max(0, idx - 1)
            st.session_state.disagree_open = False
            st.rerun()
    with nav_cols[3]:
        if st.button("Next", key="nav_next", use_container_width=True):
            st.session_state.review_idx = min(total - 1, idx + 1)
            st.session_state.disagree_open = False
            st.rerun()

    # The save callback closes over the current row + reviewer.
    def _save(*, decision: str, final_tier: int | None = None, notes: str = "") -> None:
        st.session_state.disagree_open = False
        if decision == "skip":
            # Skip just advances to the next vendor without persisting.
            st.session_state.review_idx = min(total - 1, idx + 1)
            st.rerun()
        reviewer = st.session_state.reviewer.strip() or "reviewer"
        store.append(
            ReviewDecision(
                master_id=str(row["Master_ID"]),
                canonical_name=str(row["Canonical_Name"]),
                decision=decision,
                proposed_tier=proposed,
                final_tier=final_tier,
                reviewer=reviewer,
                notes=notes,
            )
        )
        st.toast(f"Saved: {DECISION_LABELS.get(decision, decision)}", icon="✓")
        # Don't increment idx: when the filter is "pending only" the just-saved
        # vendor drops out of the list and the next pending one slides into its
        # slot. When the filter is broader the user can press Next manually.
        st.session_state.review_idx = idx
        st.rerun()

    # Two-pane layout.
    left, right = st.columns([3, 4])
    with left:
        _decision_card(
            row,
            proposed=proposed,
            store=store,
            decision_status=decision_status,
            on_save=_save,
            advanced=bool(st.session_state.advanced_mode),
        )
    with right:
        with st.container(border=True):
            st.caption("Evidence")
            _vendor_evidence_tabs(row, sheets, source)


# --------------------------------------------------------------------------
# Page: Issues
# --------------------------------------------------------------------------


def page_issues(sheets: dict[str, pd.DataFrame], candidates_path: Path) -> None:
    st.title("Issues")
    st.caption(
        "Stuff a TPRM lead should fix at the system level - not single vendor decisions."
    )

    if "Vendors" not in sheets:
        _empty_state_no_candidates(candidates_path)
        return

    gaps = sheets.get("Completeness Gaps", pd.DataFrame())
    conflicts = sheets.get("Scope Conflicts", pd.DataFrame())
    unmapped = sheets.get("Unmapped", pd.DataFrame())

    # Three clickable cards on top.
    cols = st.columns(3)
    cards = [
        ("mapping", "Mapping debt", len(gaps), "Vendors active in spend systems but missing intake."),
        ("scope", "Scope conflicts", len(conflicts), "DORA / OSP flags vs what data implies."),
        ("category", "Unmapped categories", len(unmapped), "Free-text categories without a canonical bucket."),
    ]
    for col, (key, title, count, sub) in zip(cols, cards):
        with col:
            with st.container(border=True):
                st.markdown(f"**{title}**")
                st.markdown(f"### {count}")
                st.caption(sub)
                if st.button(
                    "Show",
                    key=f"issues_btn_{key}",
                    use_container_width=True,
                    type=("primary" if st.session_state.issues_section == key else "secondary"),
                ):
                    st.session_state.issues_section = key
                    st.rerun()

    section = st.session_state.issues_section or "mapping"
    st.divider()

    if section == "mapping":
        st.subheader("Mapping debt + intake gaps")
        if gaps.empty:
            st.success("No mapping debt detected.")
        else:
            _render_issues_table(gaps, key_prefix="gap")
    elif section == "scope":
        st.subheader("Scope conflicts")
        if conflicts.empty:
            st.success("No scope conflicts detected.")
        else:
            _render_issues_table(conflicts, key_prefix="scope")
    elif section == "category":
        st.subheader("Unmapped categories")
        if unmapped.empty:
            st.success("All vendors mapped to a canonical category.")
        else:
            _render_issues_table(unmapped, key_prefix="cat")


def _render_issues_table(df: pd.DataFrame, *, key_prefix: str) -> None:
    has_master = "Master_ID" in df.columns
    st.dataframe(df, use_container_width=True, hide_index=True)
    if has_master:
        # Deep link: per-row Open in Review.
        st.caption("Jump to a specific vendor:")
        with st.expander(f"Show {min(20, len(df))} quick links", expanded=False):
            for _, row in df.head(20).iterrows():
                mid = str(row.get("Master_ID"))
                name = str(row.get("Canonical_Name") or row.get("Master_Vendor_Name") or mid)
                cols = st.columns([5, 2])
                cols[0].markdown(f"`{mid}` &middot; {name}")
                if cols[1].button("Open in Review", key=f"{key_prefix}_open_{mid}"):
                    _navigate("Review queue", master_id=mid)


# --------------------------------------------------------------------------
# Page: Export
# --------------------------------------------------------------------------


def _build_classified_df(
    vendors: pd.DataFrame,
    latest: dict[str, ReviewDecision],
) -> pd.DataFrame:
    df = vendors.copy()
    df["Reviewed_Decision"] = df["Master_ID"].map(
        lambda m: latest[m].decision if m in latest else None
    )
    df["Reviewer"] = df["Master_ID"].map(
        lambda m: latest[m].reviewer if m in latest else None
    )
    df["Reviewer_Final_Tier"] = df["Master_ID"].map(
        lambda m: latest[m].final_tier if m in latest else None
    )
    df["Reviewer_Notes"] = df["Master_ID"].map(
        lambda m: latest[m].notes if m in latest else None
    )
    df["Confirmed_Tier"] = df.apply(
        lambda r: r["Reviewer_Final_Tier"]
        if r["Reviewed_Decision"] in ("approve", "edit")
        else None,
        axis=1,
    )
    return df


def _build_issues_snapshot(sheets: dict[str, pd.DataFrame]) -> pd.DataFrame:
    pieces: list[pd.DataFrame] = []
    for label, key in (
        ("Mapping debt", "Completeness Gaps"),
        ("Scope conflict", "Scope Conflicts"),
        ("Unmapped category", "Unmapped"),
        ("Duplicate tools", "Duplicate Tools"),
    ):
        df = sheets.get(key, pd.DataFrame())
        if df.empty:
            continue
        d = df.copy()
        d.insert(0, "Issue Type", label)
        pieces.append(d)
    if not pieces:
        return pd.DataFrame(columns=["Issue Type"])
    return pd.concat(pieces, ignore_index=True, sort=False)


def _build_run_metrics(
    classified: pd.DataFrame,
    decisions: list[ReviewDecision],
) -> pd.DataFrame:
    rows: list[dict] = []
    rows.append({"Metric": "Total vendors", "Value": int(len(classified))})
    if "Final_Proposal" in classified.columns:
        for t in [1, 2, 3, 4]:
            rows.append(
                {
                    "Metric": f"Proposed Tier {t}",
                    "Value": int((classified["Final_Proposal"] == t).sum()),
                }
            )
    if "Confirmed_Tier" in classified.columns:
        rows.append(
            {
                "Metric": "Confirmed (approved or disagreed)",
                "Value": int(classified["Confirmed_Tier"].notna().sum()),
            }
        )
    if "Low_Confidence" in classified.columns:
        rows.append(
            {
                "Metric": "Low-confidence flagged",
                "Value": int(classified["Low_Confidence"].fillna(False).astype(bool).sum()),
            }
        )
    rows.append({"Metric": "Decisions logged (all)", "Value": int(len(decisions))})
    by_decision: dict[str, int] = {}
    for d in decisions:
        by_decision[d.decision] = by_decision.get(d.decision, 0) + 1
    for k, count in by_decision.items():
        rows.append({"Metric": f"Decision: {DECISION_LABELS.get(k, k)}", "Value": int(count)})
    return pd.DataFrame(rows)


def page_export(
    sheets: dict[str, pd.DataFrame],
    reviews_path: Path,
    out_path: Path,
    candidates_path: Path,
) -> None:
    st.title("Export")
    st.caption("Hand off classified vendors + audit + issues snapshot in one xlsx.")
    if "Vendors" not in sheets:
        _empty_state_no_candidates(candidates_path)
        return

    store = JsonlReviewStore(reviews_path)
    latest = store.latest_by_master_id()
    decisions = store.all()
    classified = _build_classified_df(sheets["Vendors"], latest)

    confirmed = int(classified["Confirmed_Tier"].notna().sum())
    kpi_tiles(
        [
            ("Confirmed-tier rows", confirmed, "Approved + disagreed (final tier locked in)."),
            ("Pending", int((classified["Reviewed_Decision"].isna()).sum()), None),
            ("Total", int(len(classified)), None),
        ]
    )

    with st.container(border=True):
        st.subheader("Last 5 decisions")
        if not decisions:
            st.info("No decisions logged yet.")
        else:
            recent = pd.DataFrame([d.to_dict() for d in decisions[-5:]][::-1])
            keep = [
                c
                for c in [
                    "timestamp",
                    "reviewer",
                    "canonical_name",
                    "decision",
                    "proposed_tier",
                    "final_tier",
                    "notes",
                ]
                if c in recent.columns
            ]
            st.dataframe(
                recent[keep],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "proposed_tier": tier_column("Proposed"),
                    "final_tier": tier_column("Final"),
                },
            )

    if out_path.exists():
        st.warning(
            f"`{out_path.name}` already exists in `{out_path.parent}`. "
            "Confirm to overwrite."
        )
        confirm = st.checkbox("Overwrite existing file", value=False)
    else:
        confirm = True

    can_write = confirm
    if st.button(
        "Write classified.xlsx",
        type="primary",
        disabled=not can_write,
    ):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        issues_snap = _build_issues_snapshot(sheets)
        run_metrics = _build_run_metrics(classified, decisions)
        audit_df = (
            pd.DataFrame([d.to_dict() for d in decisions])
            if decisions
            else pd.DataFrame(columns=["master_id", "decision"])
        )
        with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
            classified.to_excel(writer, sheet_name="Classified Vendors", index=False)
            audit_df.to_excel(writer, sheet_name="Audit Log", index=False)
            issues_snap.to_excel(writer, sheet_name="Issues Snapshot", index=False)
            run_metrics.to_excel(writer, sheet_name="Run Metrics", index=False)
        st.success(f"Wrote {out_path}")

    with st.expander("Preview: Classified Vendors (first 50 rows)"):
        st.dataframe(
            classified.head(50),
            use_container_width=True,
            hide_index=True,
            column_config={
                "Contract_Value_USD": money_column("Spend (USD)"),
                "Final_Proposal": tier_column("Proposed"),
                "Reviewer_Final_Tier": tier_column("Final"),
                "Confirmed_Tier": tier_column("Confirmed"),
            },
        )


# --------------------------------------------------------------------------
# Page: History
# --------------------------------------------------------------------------


def page_history(reviews_path: Path) -> None:
    st.title("History")
    st.caption("Append-only decision log. Newest first.")
    if not reviews_path.exists():
        with st.container(border=True):
            st.subheader("No decisions yet")
            st.write("Approve a few vendors on the Review queue page; they'll show up here.")
            if st.button("Refresh"):
                st.rerun()
        return

    store = JsonlReviewStore(reviews_path)
    decisions = store.all()
    if not decisions:
        with st.container(border=True):
            st.subheader("Empty audit log")
            st.write("No decisions in `reviews.jsonl` yet.")
        return

    df = pd.DataFrame([d.to_dict() for d in decisions])
    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce", utc=True)

    with st.container(border=True):
        st.subheader("Filters")
        f1, f2, f3, f4 = st.columns([2, 2, 2, 2])
        reviewers = sorted(df.get("reviewer", pd.Series([], dtype=str)).dropna().unique().tolist())
        sel_reviewer = f1.multiselect("Reviewer", reviewers, default=reviewers)
        decision_opts = sorted(df.get("decision", pd.Series([], dtype=str)).dropna().unique().tolist())
        sel_decision = f2.multiselect(
            "Decision",
            decision_opts,
            default=decision_opts,
            format_func=lambda d: DECISION_LABELS.get(d, d),
        )
        if "timestamp" in df.columns and df["timestamp"].notna().any():
            min_d = df["timestamp"].min().date()
            max_d = df["timestamp"].max().date()
            sel_from = f3.date_input("From", value=min_d, min_value=min_d, max_value=max_d)
            sel_to = f4.date_input("To", value=max_d, min_value=min_d, max_value=max_d)
        else:
            sel_from = sel_to = None

    out = df.copy()
    if sel_reviewer:
        out = out[out["reviewer"].isin(sel_reviewer)]
    if sel_decision:
        out = out[out["decision"].isin(sel_decision)]
    if sel_from is not None and sel_to is not None and "timestamp" in out.columns:
        out = out[
            (out["timestamp"].dt.date >= sel_from)
            & (out["timestamp"].dt.date <= sel_to)
        ]

    out = out.iloc[::-1].reset_index(drop=True)

    st.write(f"**{len(out)}** decisions match filters.")
    st.dataframe(
        out,
        use_container_width=True,
        hide_index=True,
        column_config={
            "proposed_tier": tier_column("Proposed"),
            "final_tier": tier_column("Final"),
        },
    )

    if not out.empty:
        st.download_button(
            "Download CSV",
            data=out.to_csv(index=False).encode("utf-8"),
            file_name="reviews_history.csv",
            mime="text/csv",
        )


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------


def _render_sidebar(
    candidates_path: Path,
    reviews_path: Path,
    inventory_path: Path,
    page: str,
) -> None:
    if APP_ICON_PATH.exists():
        logo_col, title_col = st.sidebar.columns([1, 3])
        logo_col.image(str(APP_ICON_PATH), width=56)
        with title_col:
            st.markdown("### Vendora")
            st.caption("Open the box on vendor risk.")
    else:
        st.sidebar.markdown("### Vendora")
        st.sidebar.caption("Open the box on vendor risk.")
    st.sidebar.divider()

    page_choice = st.sidebar.radio("Page", PAGES, key="page")

    st.sidebar.divider()
    st.sidebar.text_input("Reviewer name", key="reviewer", placeholder="your name")

    if page_choice == "Review queue":
        st.sidebar.markdown("**Tier filter**")
        chip_cols = st.sidebar.columns(4)
        current = set(st.session_state.tier_filter)
        for col, t in zip(chip_cols, [1, 2, 3, 4]):
            label = f"T{t}"
            on = t in current
            if col.button(
                label,
                key=f"tier_chip_{t}",
                type=("primary" if on else "secondary"),
                use_container_width=True,
            ):
                if on:
                    current.discard(t)
                else:
                    current.add(t)
                st.session_state.tier_filter = sorted(current)
                st.rerun()

        st.sidebar.checkbox("Only low-confidence", key="only_low_conf")
        st.sidebar.text_input("Search vendor", key="vendor_search", placeholder="name or master_id")
        st.sidebar.selectbox(
            "Sort",
            options=["Spend × uncertainty", "Spend desc", "Confidence asc", "Master_ID"],
            key="sort_choice",
        )
        st.sidebar.toggle("Advanced view", key="advanced_mode", help="Show 3-card breakdown + raw scores.")
        with st.sidebar.expander("More filters"):
            st.multiselect(
                "Decision status",
                options=list(DECISION_LABELS.keys()),
                format_func=lambda k: DECISION_LABELS[k],
                key="status_filter",
            )

    st.sidebar.divider()
    st.sidebar.caption(f"Candidates: `{candidates_path}`")
    st.sidebar.caption(f"Reviews: `{reviews_path}`")
    st.sidebar.caption(f"Inventory: `{inventory_path}`")


def main() -> None:
    args = _parse_args()
    candidates = Path(args.candidates)
    reviews = Path(args.reviews)
    inventory = Path(args.inventory)
    classified = candidates.parent / "classified.xlsx"

    page_icon = str(APP_ICON_PATH) if APP_ICON_PATH.exists() else ":briefcase:"
    st.set_page_config(
        page_title="Vendora",
        page_icon=page_icon,
        layout="wide",
        initial_sidebar_state="expanded",
    )
    apply_theme()

    if not _check_password():
        st.stop()

    _ensure_session_defaults()

    if _is_demo_mode():
        st.caption(
            ":lock: **Demo data** - vendor names hashed (`Vendor #XXXXXXXX`), "
            "spend bucketed to bands, dates rounded to month. "
            "No real Payoneer vendor data is rendered on this deployment."
        )

    sheets = load_sheets(str(candidates))
    source = load_source(str(inventory))

    _render_sidebar(candidates, reviews, inventory, st.session_state.page)
    page = st.session_state.page

    inject_keyboard_shortcuts()

    if page == "Dashboard":
        page_dashboard(sheets, reviews, candidates)
    elif page == "Review queue":
        page_review_queue(sheets, source, reviews, candidates)
    elif page == "Issues":
        page_issues(sheets, candidates)
    elif page == "Export":
        page_export(sheets, reviews, classified, candidates)
    elif page == "History":
        page_history(reviews)

    render_footer()


main()
