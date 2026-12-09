import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from licences import Decision, classify  # noqa: E402


@pytest.mark.parametrize("raw, decision, canonical", [
    ("CC0", Decision.ALLOWED, "CC0-1.0"),
    ("CC0 1.0 Universal", Decision.ALLOWED, "CC0-1.0"),
    ("https://creativecommons.org/publicdomain/zero/1.0/", Decision.ALLOWED, "CC0-1.0"),
    ("Public domain", Decision.ALLOWED, "PUBLIC-DOMAIN"),
    # US government wording: must not be read as "copyrighted"
    ("Public domain (not copyrighted)", Decision.ALLOWED, "PUBLIC-DOMAIN"),
    ("No known copyright restrictions", Decision.ALLOWED, "PUBLIC-DOMAIN"),
    ("CC BY 4.0", Decision.ALLOWED, "CC-BY-4.0"),
    ("cc-by-3.0", Decision.ALLOWED, "CC-BY-3.0"),
    ("https://creativecommons.org/licenses/by/4.0/", Decision.ALLOWED, "CC-BY-4.0"),
    ("own work", Decision.ALLOWED, "OWN-WORK"),
    ("CC BY-SA 4.0", Decision.SHARE_ALIKE, "CC-BY-SA-4.0"),
    ("https://creativecommons.org/licenses/by-sa/3.0/", Decision.SHARE_ALIKE, "CC-BY-SA-3.0"),
])
def test_allowed_and_share_alike(raw, decision, canonical):
    v = classify(raw)
    assert (v.decision, v.canonical) == (decision, canonical)


@pytest.mark.parametrize("raw", [
    "CC BY-NC 4.0",
    "CC BY-NC-SA 4.0",
    "CC BY-ND 4.0",
    "https://creativecommons.org/licenses/by-nc/4.0/",
    "All rights reserved",
    "© 2019 Some Lab",
    "Copyright Some Institute",
    "GFDL",
])
def test_rejected(raw):
    assert classify(raw).decision is Decision.REJECTED


@pytest.mark.parametrize("raw", [None, "", "   ", "free for education", "see website"])
def test_unknown_fails_closed(raw):
    assert classify(raw).decision is Decision.UNKNOWN
