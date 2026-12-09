"""Check data/references.bib and the evidence entries in data/regions/*.yaml.

    uv run python scripts/check_references.py               # full check (network)
    uv run python scripts/check_references.py --offline     # structure only
    uv run python scripts/check_references.py --refresh     # ignore cached metadata

Errors (exit code 1):
  * a DOI that does not resolve (Crossref, then doi.org)
  * title, first author or year that do not match the DOI's metadata
    (title similarity below 0.93 after stripping markup, accents, punctuation)
  * a retracted, withdrawn or removed paper
  * an article without DOI and without a `nodoi` justification; a database
    record without `url` and `urldate`
  * evidence that cites a key missing from references.bib, has no `kind`, or
    (toxin evidence) no `locality`; 'confirmed' toxin status without evidence

Warnings: corrections, errata and expressions of concern (read and decide);
unused references; genera whose Mediterranean toxin evidence is weak/missing.

Metadata responses are cached in .cache/ for 30 days.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import DATA, load_region  # noqa: E402
from refs import (  # noqa: E402
    BIB, Findings, check_entry_fields, check_region_evidence, clean_doi, compare, fetch, load_bib,
)


def check(offline: bool = False, refresh: bool = False, regions: list[str] | None = None,
          verbose: bool = False, bib_path: Path | None = None) -> Findings:
    out = Findings()
    bib = load_bib(bib_path or BIB)
    regions = regions or sorted(p.stem for p in (DATA / "regions").glob("*.yaml"))

    used: set[str] = set()
    for r in regions:
        used |= check_region_evidence(r, load_region(r), bib, out)

    dois: dict[str, str] = {}
    for key, e in bib.items():
        check_entry_fields(key, e, out)
        if e.get("doi"):
            d = clean_doi(e["doi"])
            if d in dois:
                out.errors.append(f"[{key}] same DOI as [{dois[d]}]")
            dois[d] = key
        if key not in used:
            out.warnings.append(f"[{key}] not cited by any region file")

    if not offline:
        for key, e in bib.items():
            if not e.get("doi"):
                continue
            try:
                meta = fetch(e["doi"], refresh=refresh)
            except Exception as exc:  # network trouble is an error, never a pass
                out.errors.append(f"[{key}] could not check DOI {e['doi']}: {exc}")
                continue
            if meta is None:
                out.errors.append(f"[{key}] DOI {e['doi']} does not resolve")
                continue
            compare(key, e, meta, out)
            if verbose:
                print(f"  checked [{key}] via {meta.source}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Check references and evidence.")
    ap.add_argument("--offline", action="store_true", help="skip DOI lookups")
    ap.add_argument("--refresh", action="store_true", help="ignore cached metadata")
    ap.add_argument("--region", action="append")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    bib = load_bib()
    print(f"references: {len(bib)} entries, "
          f"{sum(1 for e in bib.values() if e.get('doi'))} with DOI"
          f"{' (offline: DOIs not checked)' if args.offline else ''}")
    out = check(args.offline, args.refresh, args.region, args.verbose)
    for w in out.warnings:
        print(f"  warning: {w}")
    for e in out.errors:
        print(f"  ERROR:   {e}")
    if out.errors:
        sys.exit(1)
    print("  ok" if not out.warnings else "  ok (with warnings)")


if __name__ == "__main__":
    main()
