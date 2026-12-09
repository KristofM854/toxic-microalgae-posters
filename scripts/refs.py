"""References: BibTeX loading, DOI metadata lookup and comparison.

Metadata comes from the Crossref REST API. DOIs that Crossref does not know
(e.g. DataCite DOIs for datasets) are resolved through doi.org content
negotiation (CSL JSON). Nothing here invents bibliographic data: entries are
either written from these records (add_reference.py) or checked against them
(check_references.py).
"""

from __future__ import annotations

import difflib
import html
import re
import unicodedata
from dataclasses import dataclass, field

import bibtexparser

from common import DATA
from net import MISSING, get_json

BIB = DATA / "references.bib"

#: Crossref `updated-by` types that make a paper unusable / that need a look.
FATAL_UPDATES = {"retraction", "withdrawal", "removal"}
FLAG_UPDATES = {"correction", "erratum", "corrigendum", "expression_of_concern", "addendum",
                "clarification", "partial_retraction"}

TITLE_MIN_SIMILARITY = 0.93


# ------------------------------------------------------------------ BibTeX


def load_bib(path=BIB) -> dict[str, dict]:
    """{key: {"type": ..., field: value, ...}} with field names lower-cased."""
    if not path.exists():
        return {}
    lib = bibtexparser.parse_file(str(path))
    if lib.failed_blocks:
        bad = ", ".join(str(b.start_line) for b in lib.failed_blocks)
        raise SystemExit(f"{path.name}: could not parse entries starting at line(s) {bad}")
    out: dict[str, dict] = {}
    for e in lib.entries:
        if e.key in out:
            raise SystemExit(f"{path.name}: duplicate key {e.key!r}")
        d = {f.key.lower(): str(f.value) for f in e.fields}
        d["type"] = e.entry_type.lower()
        out[e.key] = d
    return out


def clean_doi(doi: str) -> str:
    doi = doi.strip()
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi, flags=re.I)
    return doi.lower()


# --------------------------------------------------------------- normalise


def plain(text: str) -> str:
    """Lower-case ASCII words only: strips TeX, HTML, accents and punctuation."""
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)                 # HTML/JATS tags
    text = re.sub(r"\\[\"'`^~=.]", "", text)               # TeX accents: {\"u} -> u
    text = re.sub(r"\\[a-zA-Z]\{(\w)\}", r"\1", text)      # \v{s}, \c{c} -> letter
    text = re.sub(r"\\[a-zA-Z]+\s*", " ", text)          # other TeX commands
    text = text.replace("{", "").replace("}", "")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^a-zA-Z0-9]+", " ", text).lower()
    return " ".join(text.split())


def first_author_family(bib_author: str) -> str:
    first = re.split(r"\s+and\s+", bib_author.strip(), maxsplit=1)[0].strip()
    if first.startswith("{") and first.endswith("}"):      # organisation
        return plain(first)
    if "," in first:
        return plain(first.split(",", 1)[0])
    return plain(first.split()[-1]) if first.split() else ""


def title_similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, plain(a), plain(b)).ratio()


# ---------------------------------------------------------------- metadata


@dataclass
class Meta:
    doi: str
    source: str                     # crossref | doi.org
    title: str
    first_author: str               # family name or organisation, plain()
    years: set[int]
    container: str = ""
    record_type: str = ""
    updates: list[dict] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


def _years(rec: dict) -> set[int]:
    ys = set()
    for k in ("issued", "published", "published-print", "published-online"):
        parts = (rec.get(k) or {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0]:
            ys.add(int(parts[0][0]))
    return ys


def _first_author(authors: list[dict]) -> str:
    if not authors:
        return ""
    a = next((x for x in authors if x.get("sequence") == "first"), authors[0])
    return plain(a.get("family") or a.get("name") or a.get("literal") or "")


def fetch(doi: str, refresh: bool = False) -> Meta | None:
    doi = clean_doi(doi)
    data = get_json(f"https://api.crossref.org/works/{doi}", namespace="crossref", refresh=refresh)
    if data is not MISSING:
        m = data["message"]
        return Meta(
            doi=doi, source="crossref",
            title=" ".join(m.get("title") or []),
            first_author=_first_author(m.get("author") or []),
            years=_years(m),
            container=" ".join(m.get("container-title") or []),
            record_type=m.get("type", ""),
            updates=m.get("updated-by") or [],
            raw=m,
        )
    # Not a Crossref DOI: try doi.org content negotiation (DataCite and others).
    data = get_json(f"https://doi.org/{doi}", namespace="doi.org", refresh=refresh,
                    headers={"Accept": "application/vnd.citationstyles.csl+json"})
    if data is MISSING:
        return None
    return Meta(
        doi=doi, source="doi.org",
        title=data.get("title") or "",
        first_author=_first_author(data.get("author") or []),
        years=_years(data),
        container=data.get("container-title") or data.get("publisher") or "",
        record_type=data.get("type", ""),
        raw=data,
    )


# ------------------------------------------------------------------ checks


@dataclass
class Findings:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def compare(key: str, entry: dict, meta: Meta, out: Findings) -> None:
    where = f"[{key}]"
    sim = title_similarity(entry.get("title", ""), meta.title)
    if sim < TITLE_MIN_SIMILARITY:
        out.errors.append(f"{where} title mismatch ({sim:.2f}):\n      bib: {entry.get('title')}\n"
                          f"      {meta.source}: {meta.title}")
    fa_bib = first_author_family(entry.get("author", ""))
    if not fa_bib or fa_bib != meta.first_author:
        out.errors.append(f"{where} first author mismatch: bib {fa_bib!r}, {meta.source} {meta.first_author!r}")
    try:
        year = int(entry.get("year", ""))
    except ValueError:
        year = None
    if year is None or (meta.years and year not in meta.years):
        out.errors.append(f"{where} year mismatch: bib {entry.get('year')!r}, "
                          f"{meta.source} {sorted(meta.years)}")

    if plain(meta.title).startswith(("retracted", "withdrawn")):
        out.errors.append(f"{where} title marks the paper as retracted/withdrawn")
    seen = set()
    for u in meta.updates:
        kind = (u.get("type") or "").lower()
        if (kind, u.get("DOI")) in seen:
            continue
        seen.add((kind, u.get("DOI")))
        notice = f"{kind} {u.get('DOI', '')} ({u.get('source', '')})"
        if kind in FATAL_UPDATES:
            out.errors.append(f"{where} {notice}: do not cite")
        elif kind in FLAG_UPDATES or kind:
            out.warnings.append(f"{where} {notice}: read the notice and decide")


def check_entry_fields(key: str, e: dict, out: Findings) -> None:
    where = f"[{key}]"
    for f in ("title", "year"):
        if not e.get(f):
            out.errors.append(f"{where} `{f}` missing")
    if not e.get("author") and not e.get("organization"):
        out.errors.append(f"{where} `author` missing")
    if e.get("doi"):
        return
    # No DOI: allowed for database records and grey literature, with justification.
    if e["type"] in ("misc", "online", "dataset", "techreport", "manual"):
        if not (e.get("url") and e.get("urldate")):
            out.errors.append(f"{where} entry without DOI needs `url` and `urldate`")
    elif not e.get("nodoi"):
        out.errors.append(f"{where} {e['type']} without DOI: add the DOI, or explain in `nodoi = {{...}}`")


EVIDENCE_KINDS = {"haedat", "checklist", "obis", "paper", "database"}
MED_STATUS = {"unreviewed", "confirmed", "weak", "missing"}


def check_region_evidence(region: str, data: dict, bib: dict, out: Findings) -> set[str]:
    """Structure of presence/toxin evidence; returns the ref keys used."""
    used: set[str] = set()
    for g in data["genera"]:
        where = f"{region}/{g['id']}"
        for list_name in ("presence_evidence", "toxin_evidence"):
            for i, ev in enumerate(g.get(list_name) or []):
                ref = ev.get("ref")
                if not ref:
                    out.errors.append(f"{where} {list_name}[{i}]: `ref` missing")
                    continue
                used.add(ref)
                if ref not in bib:
                    out.errors.append(f"{where} {list_name}[{i}]: ref {ref!r} not in references.bib")
                if ev.get("kind") not in EVIDENCE_KINDS:
                    out.errors.append(f"{where} {list_name}[{i}]: kind must be one of {sorted(EVIDENCE_KINDS)}")
                if list_name == "toxin_evidence" and not ev.get("locality"):
                    out.errors.append(f"{where} toxin_evidence[{i}]: `locality` required "
                                      "(only strains/populations from the region count)")
        for note in g.get("species_notes") or []:
            for ref in note.get("refs") or []:
                used.add(ref)
                if ref not in bib:
                    out.errors.append(f"{where} species_notes: ref {ref!r} not in references.bib")

        status = g.get("med_toxin_evidence")
        if status not in MED_STATUS:
            out.errors.append(f"{where}: med_toxin_evidence must be one of {sorted(MED_STATUS)}")
        if status == "confirmed" and not g.get("toxin_evidence"):
            out.errors.append(f"{where}: med_toxin_evidence is 'confirmed' but toxin_evidence is empty")
        approved = (g.get("review") or {}).get("status") == "approved"
        if approved and not g.get("presence_evidence"):
            out.errors.append(f"{where}: approved without presence evidence")
        if approved and status != "confirmed":
            out.warnings.append(f"{where}: approved with med_toxin_evidence '{status}' (author decision)")
        elif not approved and status in ("weak", "missing"):
            out.warnings.append(f"{where}: med_toxin_evidence '{status}': needs the author's decision")
    return used
