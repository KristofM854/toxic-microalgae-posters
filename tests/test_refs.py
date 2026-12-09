"""Offline tests for reference comparison and evidence rules (no network)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from refs import (  # noqa: E402
    Findings, Meta, check_entry_fields, check_region_evidence, clean_doi, compare,
    first_author_family, plain,
)

ENTRY = {"type": "article", "author": "M{\\\"u}ller, Anna and Smith, B.",
         "title": "Toxin production of {\\textit{Alexandrium minutum}} in the Mediterranean",
         "year": "2010", "doi": "10.1000/xyz"}


def meta(**kw):
    base = dict(doi="10.1000/xyz", source="crossref",
                title="Toxin production of <i>Alexandrium minutum</i> in the Mediterranean",
                first_author="muller", years={2010})
    base.update(kw)
    return Meta(**base)


def run(entry=ENTRY, m=None):
    out = Findings()
    compare("k", entry, m or meta(), out)
    return out


def test_plain_strips_markup_and_accents():
    assert plain("Toxin of <i>Alexandrium</i> – Müller's {\\textit{data}}") == "toxin of alexandrium muller s data"


def test_first_author_family():
    assert first_author_family("M{\\\"u}ller, Anna and Smith, B.") == "muller"
    assert first_author_family("Anna Müller and B. Smith") == "muller"
    assert first_author_family("{IOC-UNESCO} and Someone, X.") == "ioc unesco"


def test_clean_doi():
    assert clean_doi("https://doi.org/10.1016/S0041-0101(96)00168-7") == "10.1016/s0041-0101(96)00168-7"


def test_matching_entry_passes():
    out = run()
    assert out.errors == [] and out.warnings == []


def test_title_mismatch_fails():
    assert any("title mismatch" in e for e in run(m=meta(title="Something else entirely")).errors)


def test_first_author_mismatch_fails():
    assert any("first author" in e for e in run(m=meta(first_author="smith")).errors)


def test_year_mismatch_fails_but_online_year_counts():
    assert any("year mismatch" in e for e in run(m=meta(years={2011})).errors)
    assert run(m=meta(years={2009, 2010})).errors == []


def test_retraction_fails_correction_warns():
    out = run(m=meta(updates=[{"type": "retraction", "DOI": "10.1/r", "source": "publisher"}]))
    assert any("retraction" in e for e in out.errors)
    out = run(m=meta(updates=[{"type": "correction", "DOI": "10.1/c", "source": "publisher"}]))
    assert out.errors == [] and any("correction" in w for w in out.warnings)


def test_article_without_doi_needs_justification():
    out = Findings()
    check_entry_fields("k", {"type": "article", "author": "A, B", "title": "T", "year": "2000"}, out)
    assert out.errors
    out = Findings()
    check_entry_fields("k", {"type": "article", "author": "A, B", "title": "T", "year": "2000",
                             "nodoi": "journal has no DOIs"}, out)
    assert out.errors == []


def test_database_record_needs_url_and_date():
    out = Findings()
    check_entry_fields("k", {"type": "misc", "author": "{HAEDAT}", "title": "T", "year": "2019"}, out)
    assert any("url" in e for e in out.errors)


def _genus(**kw):
    g = {"id": "g", "genus": "G", "presence_evidence": [], "toxin_evidence": [],
         "med_toxin_evidence": "unreviewed", "review": {"status": "draft"}}
    g.update(kw)
    return {"genera": [g]}


def test_evidence_must_cite_known_refs_and_toxin_needs_locality():
    out = Findings()
    data = _genus(toxin_evidence=[{"ref": "missing", "kind": "paper"}])
    check_region_evidence("r", data, {}, out)
    assert any("not in references.bib" in e for e in out.errors)
    assert any("locality" in e for e in out.errors)


def test_confirmed_needs_toxin_evidence():
    out = Findings()
    check_region_evidence("r", _genus(med_toxin_evidence="confirmed"), {}, out)
    assert any("confirmed" in e for e in out.errors)


def test_weak_evidence_is_flagged_for_author():
    out = Findings()
    check_region_evidence("r", _genus(med_toxin_evidence="weak"), {}, out)
    assert any("author" in w for w in out.warnings)
