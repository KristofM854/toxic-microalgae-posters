"""Check every taxon name in the region files against WoRMS.

    uv run python scripts/check_taxonomy.py                    # all regions
    uv run python scripts/check_taxonomy.py --write-ids        # fill genus aphia_id: null
    uv run python scripts/check_taxonomy.py --toxicology-sources
        # also list the IOC-UNESCO "toxicology source" references WoRMS holds for
        # each name (a starting point for research, written to build/)

Checked names: genus, key_species, species_notes[].species, related_genera.
Open-nomenclature qualifiers (cf., aff.) are removed before matching.

Errors: name not found in WoRMS; name found but not accepted (the accepted name
is shown); genus aphia_id in the file differs from WoRMS.
Warnings: genus aphia_id not filled in.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).parent))
from common import BUILD, DATA, load_region  # noqa: E402
from net import MISSING, get_json  # noqa: E402

WORMS = "https://www.marinespecies.org/rest"
_QUAL = re.compile(r"\b(cf|aff|sp|spp)\.\s*")


@dataclass
class NameResult:
    name: str
    aphia_id: int | None = None
    status: str = ""
    accepted_name: str = ""
    accepted_id: int | None = None
    authority: str = ""
    problem: str = ""


@dataclass
class Findings:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    names: dict[str, NameResult] = field(default_factory=dict)


def strip_qualifiers(name: str) -> str:
    return " ".join(_QUAL.sub("", name).split())


def lookup(name: str, refresh: bool = False) -> NameResult:
    clean = strip_qualifiers(name)
    res = NameResult(name=clean)
    recs = get_json(f"{WORMS}/AphiaRecordsByName/{quote(clean)}",
                    params={"like": "false", "marine_only": "true"},
                    namespace="worms", refresh=refresh, min_interval=0.3)
    if recs is MISSING or not recs:
        res.problem = "not found in WoRMS"
        return res
    exact = [r for r in recs if r.get("scientificname") == clean] or recs
    accepted = [r for r in exact if r.get("status") == "accepted"]
    r = accepted[0] if accepted else exact[0]
    res.aphia_id = r.get("AphiaID")
    res.status = r.get("status") or ""
    res.authority = r.get("authority") or ""
    res.accepted_name = r.get("valid_name") or ""
    res.accepted_id = r.get("valid_AphiaID")
    if not accepted:
        res.problem = (f"status '{res.status}' ({r.get('unacceptreason') or 'no reason given'}); "
                       f"accepted name: {res.accepted_name} (AphiaID {res.accepted_id})")
    elif len(accepted) > 1:
        res.problem = f"ambiguous: {len(accepted)} accepted records ({[a['AphiaID'] for a in accepted]})"
    return res


def names_in(genus: dict) -> list[str]:
    names = [genus["genus"]]
    names += genus.get("key_species") or []
    names += [n["species"] for n in genus.get("species_notes") or [] if n.get("species")]
    names += genus.get("related_genera") or []
    return names


def check(regions: list[str], refresh: bool = False) -> Findings:
    out = Findings()
    for region in regions:
        for g in load_region(region)["genera"]:
            where = f"{region}/{g['id']}"
            for name in names_in(g):
                key = strip_qualifiers(name)
                if key not in out.names:
                    out.names[key] = lookup(name, refresh)
                res = out.names[key]
                if res.problem:
                    out.errors.append(f"{where}: {name}: {res.problem}")
            gres = out.names[g["genus"]]
            if g.get("aphia_id") is None:
                if gres.accepted_id:
                    out.warnings.append(f"{where}: aphia_id not set (WoRMS: {gres.accepted_id}; "
                                        "fill with --write-ids)")
            elif gres.accepted_id and g["aphia_id"] != gres.accepted_id:
                out.errors.append(f"{where}: aphia_id {g['aphia_id']} but WoRMS accepted id is {gres.accepted_id}")
    return out


def write_ids(region: str, names: dict[str, NameResult]) -> int:
    """Replace `aphia_id: null` inside each genus block, keeping comments intact."""
    path = DATA / "regions" / f"{region}.yaml"
    text = path.read_text(encoding="utf-8")
    n = 0
    for g in load_region(region)["genera"]:
        res = names.get(g["genus"])
        if g.get("aphia_id") is not None or not res or not res.accepted_id or res.problem:
            continue
        pattern = re.compile(rf"(- id: {re.escape(g['id'])}\n(?:(?!\n  - id:).)*?aphia_id: )null", re.S)
        text, k = pattern.subn(rf"\g<1>{res.accepted_id}", text, count=1)
        n += k
    path.write_text(text, encoding="utf-8")
    return n


def toxicology_sources(names: dict[str, NameResult], region: str, refresh: bool = False) -> Path:
    """Markdown list of WoRMS 'toxicology source' references per checked name."""
    lines = [f"# WoRMS / IOC-UNESCO toxicology sources: {region}", "",
             "Research aid generated by check_taxonomy.py. These are candidate references,",
             "not evidence: each must be read, and only strains or populations from the",
             "region count as regional toxin evidence.", ""]
    for name, res in sorted(names.items()):
        if not res.accepted_id:
            continue
        srcs = get_json(f"{WORMS}/AphiaSourcesByAphiaID/{res.accepted_id}", namespace="worms",
                        refresh=refresh, min_interval=0.3)
        tox = [s for s in (srcs if srcs is not MISSING else []) if "toxicolog" in (s.get("use") or "").lower()]
        lines.append(f"## {name} (AphiaID {res.accepted_id})")
        lines.append("")
        if not tox:
            lines.append("_no toxicology sources listed_")
        for s in tox:
            doi = f" https://doi.org/{s['doi']}" if s.get("doi") else " (no DOI)"
            lines.append(f"- {(s.get('reference') or '').strip()}{doi}")
        lines.append("")
    BUILD.mkdir(exist_ok=True)
    out = BUILD / f"worms_toxicology_sources_{region}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Check taxon names against WoRMS.")
    ap.add_argument("--region", action="append")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--write-ids", action="store_true", help="fill genus aphia_id where null")
    ap.add_argument("--toxicology-sources", action="store_true")
    args = ap.parse_args()

    regions = args.region or sorted(p.stem for p in (DATA / "regions").glob("*.yaml"))
    out = check(regions, args.refresh)
    print(f"taxonomy: {len(out.names)} names checked against WoRMS ({', '.join(regions)})")
    for name, r in sorted(out.names.items()):
        flag = "  " if not r.problem else "!!"
        print(f"  {flag} {name:32} {r.aphia_id or '-':>8}  {r.status or '-':10} {r.authority}")
    if args.write_ids:
        for region in regions:
            print(f"  wrote {write_ids(region, out.names)} aphia_id(s) into {region}.yaml")
        out = check(regions)
    if args.toxicology_sources:
        for region in regions:
            print(f"  wrote {toxicology_sources(out.names, region, args.refresh).relative_to(BUILD.parent)}")
    for w in out.warnings:
        print(f"  warning: {w}")
    for e in out.errors:
        print(f"  ERROR:   {e}")
    if out.errors:
        sys.exit(1)
    print("  ok" if not out.warnings else "  ok (with warnings)")


if __name__ == "__main__":
    main()
