"""Shared loaders for the build and check scripts."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
POSTER = ROOT / "poster"
IMAGES = ROOT / "images"
BUILD = ROOT / "build"

LANGS = ("en", "de", "fr")


def load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_region(region: str) -> dict:
    path = DATA / "regions" / f"{region}.yaml"
    if not path.exists():
        raise SystemExit(f"No region file: {path.relative_to(ROOT)}")
    return load_yaml(path)


def load_i18n(lang: str) -> dict:
    if lang not in LANGS:
        raise SystemExit(f"Unknown language {lang!r}; choose from {', '.join(LANGS)}")
    return load_yaml(POSTER / "i18n" / f"{lang}.yaml")


def load_toxin_groups() -> dict:
    return load_yaml(DATA / "toxin_groups.yaml")


def load_poster_config() -> dict:
    return load_yaml(POSTER / "config.yaml")


def load_images() -> dict[str, dict]:
    """images/images.yaml as {id: entry}. Missing file -> no images."""
    path = IMAGES / "images.yaml"
    if not path.exists():
        return {}
    data = load_yaml(path) or {}
    return {entry["id"]: entry for entry in data.get("images") or []}


def sources_url(config: dict, region: str, lang: str) -> str:
    return config["sources_url"].format(region=region, lang=lang)


def draft_reasons(config: dict, data: dict, t: dict, lang: str) -> list[str]:
    """Why a poster or web page must carry the draft mark (empty list: final)."""
    reasons = []
    if config.get("sources_url_is_placeholder"):
        reasons.append("sources_url in poster/config.yaml is a placeholder")
    unapproved = [g["id"] for g in data["genera"]
                  if (g.get("review") or {}).get("status") != "approved"]
    if unapproved:
        reasons.append(f"genera not approved: {', '.join(unapproved)}")
    if (t.get("_meta") or {}).get("status") != "approved":
        reasons.append(f"poster/i18n/{lang}.yaml is not approved")
    return reasons


_QUALIFIERS = {"cf.", "aff.", "sp.", "spp."}


def abbreviate(binomial: str) -> str:
    """'Alexandrium minutum' -> 'A. minutum'; keeps qualifiers such as 'cf.'."""
    parts = binomial.split()
    if len(parts) < 2:
        return binomial
    return f"{parts[0][0]}. " + " ".join(parts[1:])


def species_html(genus: dict, t: dict) -> str:
    """Species line for a cell: italic names, roman qualifiers and notes."""

    def italic_name(name: str) -> str:
        words = []
        for w in name.split():
            words.append(f'<span class="qual">{w}</span>' if w in _QUALIFIERS else w)
        return "<i>" + " ".join(words) + "</i>"

    bits: list[str] = []
    species = [italic_name(abbreviate(s)) for s in genus.get("key_species") or []]
    if species:
        line = ", ".join(species)
        if genus.get("more_species"):
            line += f" {t['cell']['and_others']}"
        bits.append(line)
    if genus.get("related_genera"):
        names = ", ".join(f"<i>{g}</i>" for g in genus["related_genera"])
        bits.append(f"{t['cell']['also']} {names}")
    if genus.get("regional_status") == "emerging":
        bits.append(t["cell"]["emerging"])
    html = "; ".join(bits)
    if genus.get("habitat") == "benthic":
        html = f"{html} ({t['cell']['benthic']})".strip()
    # Guard: only markup we generated ourselves.
    assert not re.search(r"<(?!/?(i|span)\b)", html), html
    return html
