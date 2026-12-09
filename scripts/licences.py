"""Licence classification for poster images.

Ported from KristofM854/plankton-poster (src/plankton/images/license_filter.py),
with these changes:
  * "not copyrighted" / "no known copyright" (US government wording) no longer
    trips the all-rights-reserved rule;
  * own work is a licence class of its own;
  * CC BY-SA is classified separately so callers can require an explicit
    share-alike decision before it is used;
  * the canonical form keeps the CC version (e.g. CC-BY-4.0) when one is given.

Fails closed: anything not clearly recognised is UNKNOWN, which the image check
treats as not allowed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class Decision(str, Enum):
    ALLOWED = "allowed"            # own work, CC0, public domain, CC BY
    SHARE_ALIKE = "share_alike"    # CC BY-SA: allowed only after an explicit decision
    REJECTED = "rejected"          # NC, ND, all rights reserved, GFDL-only
    UNKNOWN = "unknown"            # unrecognised or missing: not allowed


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    canonical: str | None
    reason: str


_VERSION = re.compile(r"(\d\.\d)")

# Phrases that state the absence of copyright; removed before the reject rules
# run, so "not copyrighted" is not read as "copyrighted".
_NO_COPYRIGHT = re.compile(
    r"not\s+copyright(ed)?|no\s+known\s+copyright(\s+restrictions)?|"
    r"not\s+subject\s+to\s+copyright|free\s+of\s+copyright|copyright[\s-]*free"
)

_REJECT: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bnc\b|non[\s\-]*commercial"), "NonCommercial clause"),
    (re.compile(r"\bnd\b|no[\s\-]*deriv"), "NoDerivatives clause"),
    (re.compile(r"all\s*rights\s*reserved|\bcopyright(ed)?\b|\(c\)\s*\d{4}|©"), "all rights reserved"),
    (re.compile(r"\bgfdl\b|gnu\s+free\s+documentation"), "GFDL is impractical for print (pick a CC licence if dual-licensed)"),
]

_OWN = re.compile(r"^\s*own[\s\-_]*work\s*$")
_CC0 = re.compile(r"\bcc[\s\-_]*0\b|cc[\s\-_]*zero|creative\s*commons\s*zero|publicdomain/zero")
_PD = re.compile(r"public[\s\-_]*domain|\bpdm\b|publicdomain/mark|no\s*rights\s*reserved")
_BY_SA = re.compile(r"\bcc[\s\-_]*by[\s\-_]*sa\b|attribution[\s\-]*share[\s\-]*alike|creativecommons\.org/licenses/by-sa")
_BY = re.compile(r"\bcc[\s\-_]*by\b|^attribution\b|creativecommons\.org/licenses/by/")


def classify(raw: str | None) -> Verdict:
    if raw is None or not str(raw).strip():
        return Verdict(Decision.UNKNOWN, None, "no licence stated")

    text = str(raw).strip().lower()
    if _OWN.search(text):
        return Verdict(Decision.ALLOWED, "OWN-WORK", "author's own work")

    scrubbed = _NO_COPYRIGHT.sub(" ", text)
    for pattern, reason in _REJECT:
        if pattern.search(scrubbed):
            return Verdict(Decision.REJECTED, None, reason)

    version = _VERSION.search(text)
    v = f"-{version.group(1)}" if version else ""

    if _CC0.search(text):
        return Verdict(Decision.ALLOWED, "CC0-1.0", "CC0")
    if _PD.search(text) or _NO_COPYRIGHT.search(text):
        return Verdict(Decision.ALLOWED, "PUBLIC-DOMAIN", "public domain")
    if _BY_SA.search(text):
        return Verdict(Decision.SHARE_ALIKE, f"CC-BY-SA{v}", "CC BY-SA: share-alike applies")
    if _BY.search(text):
        return Verdict(Decision.ALLOWED, f"CC-BY{v}", "CC BY")
    return Verdict(Decision.UNKNOWN, None, f"unrecognised licence: {raw!r}")
