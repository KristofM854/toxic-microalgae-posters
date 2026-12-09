"""Build the sources and credits web page that the poster's QR code points to.

    uv run python scripts/build_web.py --region mediterranean [--lang en ...]

Writes build/web/<region>/<lang>/index.html: one self-contained HTML file per
language (inline CSS, no scripts, no external fonts or trackers), so it can be
uploaded as-is to any static host. The path matches `sources_url` in
poster/config.yaml ({region}/{lang}).

Content comes only from the repository: data/regions/<region>.yaml (evidence),
data/references.bib (references), images/images.yaml (credits) and the i18n
files. The page carries the same draft mark as the poster.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

import jinja2
from markupsafe import Markup, escape

sys.path.insert(0, str(Path(__file__).parent))
from common import (  # noqa: E402
    BUILD, LANGS, ROOT, abbreviate, draft_reasons, load_i18n, load_images,
    load_poster_config, load_region, load_toxin_groups,
)
from refs import load_bib  # noqa: E402

TEMPLATES = ROOT / "web" / "templates"
WORMS_URL = "https://www.marinespecies.org/aphia.php?p=taxdetails&id={id}"
MAX_AUTHORS = 6

# TeX accent commands that Crossref-derived entries may still contain.
_ACCENTS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303",
            "=": "\u0304", ".": "\u0307", "v": "\u030c", "c": "\u0327", "u": "\u0306"}


# ------------------------------------------------------------------ TeX text


def tex_to_html(text: str) -> Markup:
    """BibTeX field value -> safe HTML (italics kept, accents resolved)."""
    import unicodedata

    def accent(m: re.Match) -> str:
        cmd = m.group(1) or m.group(3)
        letter = m.group(2) or m.group(4) or m.group(5)
        return unicodedata.normalize("NFC", letter + _ACCENTS[cmd])

    # Accents first: escaping would turn the quote in {\"u} into an entity.
    # {\"u} \'{e}  and letter commands {\v c} \v{c}
    s = re.sub(r"\{?\\([`'^\"~=.])\{?([A-Za-z])\}?\}?"
               r"|\{?\\([vcu])(?:\{([A-Za-z])\}|\s+([A-Za-z]))\}?", accent, text or "")
    s = str(escape(s))
    s = s.replace(r"\&amp;", "&amp;").replace(r"\%", "%").replace(r"\#", "#")
    for _ in range(3):  # nested \textit{...}
        s = re.sub(r"\\(?:textit|emph)\{([^{}]*)\}", r"<i>\1</i>", s)
    s = s.replace("{", "").replace("}", "")
    s = re.sub(r"\s+", " ", s).strip()
    assert "\\" not in s, f"unhandled TeX in: {text!r}"
    return Markup(s)


def split_authors(field: str) -> list[str]:
    return [a.strip() for a in re.split(r"\s+and\s+", field or "") if a.strip()]


def format_author(name: str) -> str:
    """'Zmerli Triki, Habiba' -> 'Zmerli Triki H'; '{Org}' stays as is."""
    if name.startswith("{") and name.endswith("}"):
        return name[1:-1]
    if "," not in name:
        return name
    family, given = (p.strip() for p in name.split(",", 1))
    initials = "".join(p[0] for p in re.split(r"[\s\-.]+", given) if p)
    return f"{family} {initials}".strip()


def short_cite(entry: dict) -> Markup:
    """'Zingone et al. 2021', 'Abadie & Hess 2015', 'Hess 2013'."""
    fams = [tex_to_html(a.strip("{}").split(",")[0])
            for a in split_authors(entry.get("author", ""))] or [Markup("Anon.")]
    if len(fams) == 1:
        who = fams[0]
    elif len(fams) == 2:
        who = fams[0] + Markup(" &amp; ") + fams[1]
    else:
        who = fams[0] + Markup(" et al.")
    return who + Markup(" ") + escape(entry.get("year", "n.d."))


def full_reference(entry: dict) -> Markup:
    authors = [format_author(a) for a in split_authors(entry.get("author", ""))]
    if len(authors) > MAX_AUTHORS:
        authors = authors[:MAX_AUTHORS] + ["et al."]
    parts = [tex_to_html(", ".join(authors)) + Markup(f" ({escape(entry.get('year', 'n.d.'))})."),
             tex_to_html(entry.get("title", "")) + Markup(".")]
    venue = entry.get("journal") or entry.get("booktitle") or entry.get("publisher") or ""
    if venue:
        v = Markup("<i>") + tex_to_html(venue) + Markup("</i>")
        if entry.get("volume"):
            v += Markup(" ") + escape(entry["volume"])
            if entry.get("number"):
                v += Markup(f"({escape(entry['number'])})")
        if entry.get("pages"):
            v += Markup(", ") + escape(entry["pages"].replace("--", "–"))
        parts.append(v + Markup("."))
    if entry.get("doi"):
        doi = escape(entry["doi"])
        parts.append(Markup(f'<a href="https://doi.org/{doi}">https://doi.org/{doi}</a>'))
    elif entry.get("url"):
        url = escape(entry["url"])
        seen = f" ({escape(entry['urldate'])})" if entry.get("urldate") else ""
        parts.append(Markup(f'<a href="{url}">{url}</a>{seen}'))
    return Markup(" ").join(parts)


def sort_key(item: tuple[str, dict]) -> tuple:
    key, e = item
    first = split_authors(e.get("author", ""))
    fam = first[0].split(",")[0] if first else key
    return (re.sub(r"[^a-z]", "", fam.lower()), e.get("year", ""), key)


# ------------------------------------------------------------------ context


def italic_species(name: str) -> Markup:
    words = [Markup(f"</i>{escape(w)}<i>") if w in {"cf.", "aff.", "sp.", "spp."}
             else escape(w) for w in name.split()]
    return Markup("<i>") + Markup(" ").join(words) + Markup("</i>")


def build_context(region: str, lang: str, generated: dt.date) -> tuple[dict, list[str]]:
    data = load_region(region)
    t = load_i18n(lang)
    config = load_poster_config()
    groups = load_toxin_groups()
    images = load_images()
    bib = load_bib()

    cited: list[str] = []

    def cite(key: str) -> dict:
        if key not in bib:
            raise SystemExit(f"{region}: reference {key!r} is not in data/references.bib "
                             "(run scripts/check_references.py)")
        if key not in cited:
            cited.append(key)
        return {"key": key, "label": short_cite(bib[key])}

    genera = []
    for g in data["genera"]:
        def evidence(items):
            return [dict({"locality": None, "note": None}, **ev, cite=cite(ev["ref"]),
                         taxa_html=Markup(", ").join(italic_species(x) for x in ev.get("taxa") or []))
                    for ev in items or []]

        notes = [dict(n, species_html=italic_species(n["species"]),
                      cites=[cite(r) for r in n.get("refs") or []])
                 for n in g.get("species_notes") or []]
        image = images.get(g.get("image") or "")
        genera.append(dict(
            {"habitat": None, "more_species": False, "regional_status": None},
            **g,
            species_html=Markup(", ").join(italic_species(s) for s in g.get("key_species") or []),
            related_html=Markup(", ").join(italic_species(s) for s in g.get("related_genera") or []),
            worms_url=WORMS_URL.format(id=g["aphia_id"]) if g.get("aphia_id") else None,
            notes=notes,
            presence=evidence(g.get("presence_evidence")),
            toxins=evidence(g.get("toxin_evidence")),
            image_entry=image,
            route_names=[t["routes"][r] for r in g.get("routes") or []],
        ))

    references = [dict(key=k, html=full_reference(bib[k]))
                  for k, _ in sorted(((k, bib[k]) for k in cited), key=sort_key)]

    image_credits = []
    for g in genera:
        e = g["image_entry"]
        if e and e not in image_credits:
            image_credits.append({"source_url": None, "licence_url": None, "changes": None, **e})

    used_groups = list(dict.fromkeys(g["toxin_group"] for g in data["genera"]))
    title = t["regions"][region]["title"]
    ed = config["edition"]
    reasons = draft_reasons(config, data, t, lang)
    ctx = dict(
        lang=lang,
        langs=LANGS,
        region=region,
        t=t,
        w=t["web"],
        title=title,
        page_title=t["web"]["page_title"].format(title=title),
        genera=genera,
        groups=groups["groups"],
        used_groups=used_groups,
        references=references,
        image_credits=image_credits,
        about=t["web"]["about"].format(author=config["author"]["name"]),
        version_line=t["web"]["version"].format(
            version=ed["version"], year=ed["year"], records_up_to=ed["records_up_to"],
            generated=generated.isoformat()),
        draft=bool(reasons),
        abbreviate=abbreviate,
    )
    return ctx, reasons


def render(region: str, lang: str, generated: dt.date | None = None) -> tuple[str, list[str]]:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATES),
        autoescape=True,
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    ctx, reasons = build_context(region, lang, generated or dt.date.today())
    css = (TEMPLATES / "sources.css").read_text(encoding="utf-8")
    html = env.get_template("sources.html.j2").render(css=Markup(css), **ctx)
    return html, reasons


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the sources and credits web page.")
    ap.add_argument("--region", required=True)
    ap.add_argument("--lang", action="append", choices=LANGS,
                    help="language(s); default: all")
    args = ap.parse_args()

    all_reasons: list[str] = []
    for lang in args.lang or LANGS:
        html, reasons = render(args.region, lang)
        out = BUILD / "web" / args.region / lang / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html, encoding="utf-8")
        print(f"{out.relative_to(ROOT)}" + ("  (DRAFT)" if reasons else ""))
        all_reasons += [r for r in reasons if r not in all_reasons]
    if all_reasons:
        print("Draft, marked on the page:")
        for r in all_reasons:
            print(f"  - {r}")


if __name__ == "__main__":
    main()
