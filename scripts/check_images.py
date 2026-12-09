"""Check that every image used on a poster may be printed and sold.

    uv run python scripts/check_images.py                 # all regions
    uv run python scripts/check_images.py --region mediterranean
    uv run python scripts/check_images.py --strict        # low resolution is an error too

Errors (exit code 1, and build_poster.py refuses to build):
  * image id used on a poster but missing from images/images.yaml
  * licence not allowed (NC, ND, all rights reserved, GFDL, unknown, missing)
  * CC BY-SA without `share_alike_approved: true`
  * missing attribution, creator, source URL (except own work), retrieval date
    or changes note
  * source points to the IAEA (images from the author's IAEA work are excluded)
  * file missing, or only a Git LFS pointer (run `git lfs pull`)

Warnings:
  * resolution below 300 dpi at the A2 slot size (error with --strict)
  * entries in images.yaml not used on any poster
  * files in images/originals or images/processed without an entry
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from common import DATA, IMAGES, load_images, load_region  # noqa: E402
from licences import Decision, classify  # noqa: E402

#: Image slot of a genus cell at A3, measured from the rendered template
#: (.cell .image). A2 is this times sqrt(2). Update if the layout changes.
SLOT_MM_A3 = (85.67, 53.11)
A2_SCALE = 2 ** 0.5
MIN_DPI = 300

_LFS_POINTER = b"version https://git-lfs.github.com/spec/"
_BLOCKED_SOURCES = ("iaea.org", "iaea")


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)


def required_pixels(dpi: int = MIN_DPI) -> tuple[int, int]:
    w_mm, h_mm = (v * A2_SCALE for v in SLOT_MM_A3)
    return round(w_mm / 25.4 * dpi), round(h_mm / 25.4 * dpi)


def effective_dpi(width_px: int, height_px: int) -> float:
    """DPI at A2 once the image is scaled to cover the slot (CSS object-fit: cover)."""
    w_in, h_in = (v * A2_SCALE / 25.4 for v in SLOT_MM_A3)
    return min(width_px / w_in, height_px / h_in)


def check_entry(img_id: str, e: dict, report: Report, strict: bool) -> None:
    where = f"images.yaml [{img_id}]"

    verdict = classify(e.get("licence"))
    own = verdict.canonical == "OWN-WORK"
    if verdict.decision in (Decision.REJECTED, Decision.UNKNOWN):
        report.error(f"{where}: licence not allowed: {verdict.reason}")
    elif verdict.decision is Decision.SHARE_ALIKE and e.get("share_alike_approved") is not True:
        report.error(f"{where}: {verdict.canonical} needs `share_alike_approved: true` "
                     "(author decision: share-alike may extend to the poster)")

    for key in ("attribution", "creator", "changes"):
        if not str(e.get(key) or "").strip():
            report.error(f"{where}: `{key}` is missing")
    if not own and not str(e.get("source_url") or "").strip():
        report.error(f"{where}: `source_url` is missing")
    if verdict.canonical and verdict.canonical.startswith("CC-BY") and not e.get("licence_url"):
        report.warn(f"{where}: `licence_url` is missing (CC licences ask for a link)")

    retrieved = e.get("retrieved")
    if not own:
        if isinstance(retrieved, str):
            try:
                retrieved = dt.date.fromisoformat(retrieved)
            except ValueError:
                retrieved = None
        if not isinstance(retrieved, dt.date):
            report.error(f"{where}: `retrieved` must be a date (YYYY-MM-DD)")

    source = str(e.get("source_url") or "").lower() + " " + str(e.get("creator") or "").lower()
    if any(b in source for b in _BLOCKED_SOURCES):
        report.error(f"{where}: IAEA source: images from IAEA work are not allowed")

    for key in ("file", "original"):
        rel = e.get(key)
        if not rel:
            report.error(f"{where}: `{key}` is missing")
            continue
        path = IMAGES / rel
        if not path.exists():
            report.error(f"{where}: {key} {rel} does not exist")
            continue
        with path.open("rb") as fh:
            if fh.read(len(_LFS_POINTER)) == _LFS_POINTER:
                report.error(f"{where}: {rel} is a Git LFS pointer; run `git lfs pull`")
                continue
        if key == "file":
            with Image.open(path) as im:
                w, h = im.size
            dpi = effective_dpi(w, h)
            if dpi < MIN_DPI:
                need_w, need_h = required_pixels()
                msg = (f"{where}: {w} x {h} px gives {dpi:.0f} dpi at A2 "
                       f"(need {MIN_DPI}; about {need_w} x {need_h} px for the slot)")
                (report.error if strict else report.warn)(msg)


def regions() -> list[str]:
    return sorted(p.stem for p in (DATA / "regions").glob("*.yaml"))


def check(region_names: list[str], strict: bool = False) -> Report:
    report = Report()
    images = load_images()

    used: set[str] = set()
    for region in region_names:
        for g in load_region(region)["genera"]:
            img_id = g.get("image")
            if not img_id:
                continue
            used.add(img_id)
            if img_id not in images:
                report.error(f"{region}/{g['id']}: image {img_id!r} is not in images/images.yaml")

    seen_ids: set[str] = set()
    for img_id, e in images.items():
        if img_id in seen_ids:
            report.error(f"images.yaml: duplicate id {img_id!r}")
        seen_ids.add(img_id)
        if img_id in used:
            check_entry(img_id, e, report, strict)
        else:
            report.warn(f"images.yaml [{img_id}]: not used on any poster (not checked)")

    registered = {e.get(k) for e in images.values() for k in ("file", "original")}
    for folder in ("originals", "processed"):
        for path in sorted((IMAGES / folder).iterdir()):
            rel = f"{folder}/{path.name}"
            if path.name != "README.md" and rel not in registered:
                report.warn(f"{rel}: file has no entry in images.yaml")
    return report


def credits(region: str) -> list[str]:
    """Attribution lines for a region's poster, in grid order, without duplicates."""
    images = load_images()
    out: list[str] = []
    for g in load_region(region)["genera"]:
        e = images.get(g.get("image") or "")
        if e and e.get("attribution") and e["attribution"] not in out:
            out.append(e["attribution"])
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Check image licences and quality.")
    ap.add_argument("--region", action="append", help="region(s) to check; default all")
    ap.add_argument("--strict", action="store_true", help="treat low resolution as an error")
    args = ap.parse_args()

    names = args.region or regions()
    report = check(names, strict=args.strict)
    used = sum(1 for r in names for g in load_region(r)["genera"] if g.get("image"))
    total = sum(len(load_region(r)["genera"]) for r in names)
    print(f"images: {used}/{total} genus cells have an image ({', '.join(names)}); "
          f"minimum for print: {'x'.join(map(str, required_pixels()))} px")
    for w in report.warnings:
        print(f"  warning: {w}")
    for e in report.errors:
        print(f"  ERROR:   {e}")
    if report.errors:
        sys.exit(1)
    print("  ok" if not report.warnings else "  ok (with warnings)")


if __name__ == "__main__":
    main()
