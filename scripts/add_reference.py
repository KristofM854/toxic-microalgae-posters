"""Add a reference to data/references.bib from its DOI record, never by hand.

    uv run python scripts/add_reference.py --doi 10.xxxx/yyyy [--key name2020word]
    uv run python scripts/add_reference.py --doi 10.xxxx/yyyy --dry-run

Database records without DOI (e.g. a HAEDAT event, an OBIS query):

    uv run python scripts/add_reference.py --misc --key haedat_es_2019_01 \\
        --title "HAEDAT event ES-19-001" --author "{IOC-ICES-PICES HAEDAT}" \\
        --year 2019 --url "http://haedat.iode.org/viewEvent.php?eventID=..." \\
        --note "PSP event, Catalonia"

Every entry records where its metadata came from and when (`addedfrom`).
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from refs import BIB, clean_doi, fetch, load_bib, plain  # noqa: E402

_STOP = {"a", "an", "the", "of", "on", "in", "and", "for", "to", "from", "by", "with", "new"}


def tex_escape(text: str) -> str:
    text = re.sub(r"<(i|em)>(.*?)</\1>", r"\\textit{\2}", text, flags=re.S)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text.replace("&", r"\&").replace("%", r"\%").replace("#", r"\#")


def make_key(family: str, year: int | str, title: str, existing: set[str]) -> str:
    fam = unicodedata.normalize("NFKD", family)
    fam = re.sub(r"[^a-z]", "", fam.encode("ascii", "ignore").decode().lower()) or "anon"
    word = next((w for w in plain(title).split() if w not in _STOP and not w.isdigit()), "x")
    base = f"{fam}{year}{word}"
    key, n = base, 0
    while key in existing:
        n += 1
        key = base + "abcdefghijklmnopqrstuvwxyz"[n - 1]
    return key


def format_entry(entry_type: str, key: str, fields: list[tuple[str, str]]) -> str:
    width = max(len(k) for k, _ in fields)
    lines = [f"@{entry_type}{{{key},"]
    lines += [f"  {k.ljust(width)} = {{{v}}}," for k, v in fields if v]
    lines.append("}")
    return "\n".join(lines) + "\n"


def from_doi(doi: str, key: str | None, existing: set[str]) -> tuple[str, str]:
    meta = fetch(doi, refresh=True)
    if meta is None:
        raise SystemExit(f"DOI {doi} not found at Crossref or doi.org")
    m = meta.raw
    authors = []
    for a in m.get("author") or []:
        if a.get("family"):
            authors.append(f"{a['family']}, {a.get('given', '')}".strip().rstrip(","))
        elif a.get("name") or a.get("literal"):
            authors.append("{" + (a.get("name") or a.get("literal")) + "}")
    year = min(meta.years) if meta.years else ""
    family = (m.get("author") or [{}])[0].get("family") or meta.first_author
    key = key or make_key(family, year, meta.title, existing)

    rtype = meta.record_type
    if rtype in ("journal-article", "article-journal"):
        entry_type, container_field = "article", "journal"
    elif rtype in ("book-chapter", "chapter"):
        entry_type, container_field = "incollection", "booktitle"
    elif rtype in ("book", "monograph", "edited-book"):
        entry_type, container_field = "book", "series"
    elif rtype in ("dataset",):
        entry_type, container_field = "misc", "howpublished"
    else:
        entry_type, container_field = "misc", "howpublished"

    fields = [
        ("author", " and ".join(authors)),
        ("title", tex_escape(meta.title)),
        (container_field, tex_escape(meta.container)),
        ("year", str(year)),
        ("volume", str(m.get("volume") or "")),
        ("number", str(m.get("issue") or "")),
        ("pages", str(m.get("page") or "").replace("-", "--")),
        ("publisher", m.get("publisher", "") if entry_type != "article" else ""),
        ("doi", clean_doi(doi)),
        ("addedfrom", f"{meta.source}, {dt.date.today().isoformat()}"),
    ]
    return key, format_entry(entry_type, key, fields)


def main() -> None:
    ap = argparse.ArgumentParser(description="Add a reference from its DOI record.")
    ap.add_argument("--doi")
    ap.add_argument("--key")
    ap.add_argument("--misc", action="store_true", help="database record without DOI")
    ap.add_argument("--title")
    ap.add_argument("--author")
    ap.add_argument("--year")
    ap.add_argument("--url")
    ap.add_argument("--urldate", default=dt.date.today().isoformat())
    ap.add_argument("--note")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    bib = load_bib()
    existing = set(bib)
    if args.misc:
        missing = [f for f in ("key", "title", "author", "year", "url") if not getattr(args, f)]
        if missing:
            raise SystemExit(f"--misc needs: {', '.join('--' + m for m in missing)}")
        key = args.key
        text = format_entry("misc", key, [
            ("author", args.author), ("title", args.title), ("year", args.year),
            ("url", args.url), ("urldate", args.urldate), ("note", args.note or ""),
            ("addedfrom", f"database record, {dt.date.today().isoformat()}"),
        ])
    elif args.doi:
        doi = clean_doi(args.doi)
        dup = [k for k, e in bib.items() if clean_doi(e.get("doi", "")) == doi]
        if dup:
            raise SystemExit(f"DOI already in references.bib as [{dup[0]}]")
        key, text = from_doi(doi, args.key, existing)
    else:
        raise SystemExit("give --doi, or --misc with its fields")

    if key in existing:
        raise SystemExit(f"key {key!r} already exists")
    if args.dry_run:
        print(text)
        return
    with BIB.open("a", encoding="utf-8") as fh:
        fh.write("\n" + text)
    print(f"added [{key}]\n{text}")


if __name__ == "__main__":
    main()
