"""PII redaction for any payload that leaves the process.

This is applied by callers before invoking a real LLM provider. The mock
client does not need it (its output never leaves the process), but the
Streamlit UI uses the redacted form when displaying previews of "what we
would send to the LLM" so the demo is honest about the contract.

The list of redacted fields mirrors the PII columns on `Master Sheet`:
- Vendor Contact Name / Email
- Business Owner
- Requester email (Coupa)
- Invoice Approver (Coupa)
- Sharepoint Link (may contain identifying paths)
- Notes / Notes/Escalations / NotesFlags (may contain free-text PII)

Commercial figures (PO Amount, Contract Value) are *kept* because the tier
engine genuinely needs them; if your provider can't see commercial data,
swap them out for bucketed labels here.
"""

from __future__ import annotations

import copy
import re
from typing import Any

PII_FIELDS = frozenset(
    {
        "Vendor Contact Name",
        "Vendor Contact Email",
        "Business Owner",
        "Requester email",
        "Invoice Approver",
        "Sharepoint Link",
        "Notes/Escalations",
        "NotesFlags",
        "Assigned Analyst",
    }
)

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _redact_string(s: Any) -> Any:
    if not isinstance(s, str):
        return s
    return _EMAIL_RE.sub("[redacted-email]", s)


def redact(payload: Any) -> Any:
    """Return a deep-copied payload with PII fields stripped / blanked.

    Works on dicts (drops/blanks PII keys), lists (recurses), and strings
    (regex-redacts emails). Other scalars pass through unchanged.
    """
    if isinstance(payload, dict):
        out: dict = {}
        for k, v in payload.items():
            if k in PII_FIELDS:
                out[k] = "[redacted]"
            else:
                out[k] = redact(v)
        return out
    if isinstance(payload, list):
        return [redact(x) for x in payload]
    if isinstance(payload, str):
        return _redact_string(payload)
    return copy.deepcopy(payload) if hasattr(payload, "copy") else payload


__all__ = ["redact", "PII_FIELDS"]
