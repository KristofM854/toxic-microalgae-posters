"""Build one poster in one language.

    uv run python scripts/build_poster.py --region mediterranean --lang en --size A2 --bleed

Writes to build/:
  <region>_<lang>_<size>[_bleed].pdf   print PDF (fonts embedded, TrimBox/BleedBox set)
  <region>_<lang>_preview.png          low-resolution preview image
  <region>_<lang>_preview.pdf          low-resolution A3 PDF without bleed (free version)

The layout is defined once in A3 millimetres. A2 is an exact sqrt(2) scale of
A3, so A2 output is the A3 layout scaled uniformly at PDF time.

Set CHROMIUM_EXECUTABLE to use a specific Chromium binary instead of the one
installed by `playwright install chromium`.
"""

from __future__ import annotations

import argparse
import base64
import math
import os
import sys
from pathlib import Path

import jinja2
import pikepdf
from PIL import Image
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from common import (  # noqa: E402
    BUILD, IMAGES, POSTER, ROOT, load_i18n, load_images, load_poster_config,
    load_region, load_toxin_groups, sources_url, species_html,
)
from check_images import check as check_images  # noqa: E402
from check_images import credits as image_credits  # noqa: E402
from check_references import check as check_references  # noqa: E402
from make_qr import qr_svg  # noqa: E402

A3_MM = (297.0, 420.0)
SIZES = {"A3": 1.0, "A2": math.sqrt(2)}
BLEED_MM = 3.0
MM_TO_PT = 72.0 / 25.4
PREVIEW_MAX_PX = 900
#: Static instances cut from the variable fonts: (css family, style, weight, file, axes).
FONT_INSTANCES = [
    ("Space Grotesk", "normal", 500, "SpaceGrotesk/SpaceGrotesk[wght].ttf", {"wght": 500}),
    ("Space Grotesk", "normal", 700, "SpaceGrotesk/SpaceGrotesk[wght].ttf", {"wght": 700}),
    ("Inter", "normal", 400, "Inter/Inter[opsz,wght].ttf", {"wght": 400, "opsz": 14}),
    ("Inter", "normal", 600, "Inter/Inter[opsz,wght].ttf", {"wght": 600, "opsz": 14}),
    ("Inter", "italic", 400, "Inter/Inter-Italic[opsz,wght].ttf", {"wght": 400, "opsz": 14}),
    ("Inter", "italic", 500, "Inter/Inter-Italic[opsz,wght].ttf", {"wght": 500, "opsz": 14}),
    ("Inter", "italic", 700, "Inter/Inter-Italic[opsz,wght].ttf", {"wght": 700, "opsz": 28}),
]
#: Every font in the PDF must be one of these; anything else is a fallback.
ALLOWED_FONT_PREFIXES = ("Inter", "SpaceGrotesk", "Space Grotesk", "Space-Grotesk")  # longest side of images in the low-resolution outputs


# --------------------------------------------------------------------- context


def build_context(region: str, lang: str, bleed_mm: float, scale: float,
                  preview: bool, tmp: Path) -> tuple[dict, list[str]]:
    """Everything the template needs, plus the reasons this build is a draft."""
    data = load_region(region)
    t = load_i18n(lang)
    groups_file = load_toxin_groups()
    config = load_poster_config()
    images = load_images()

    icons = {r: (ROOT / "icons" / f"{r}.svg").read_text(encoding="utf-8")
             for r in groups_file["routes"]}

    genera = []
    for g in data["genera"]:
        g = dict(g)
        g["species_html"] = species_html(g, t)
        g["image_src"] = None
        if g.get("image"):
            entry = images.get(g["image"])
            if entry is None:
                raise SystemExit(f"{g['id']}: image id {g['image']!r} not in images/images.yaml")
            src = IMAGES / entry["file"]
            if preview:
                src = _downscale(src, tmp)
            g["image_src"] = src.as_uri()
        genera.append(g)

    if len(genera) != 9:
        print(f"warning: layout is a 3 x 3 grid but {region} has {len(genera)} genera")

    used_groups = list(dict.fromkeys(g["toxin_group"] for g in genera))

    draft_reasons = []
    if config.get("sources_url_is_placeholder"):
        draft_reasons.append("sources_url in poster/config.yaml is a placeholder")
    unapproved = [g["id"] for g in genera if (g.get("review") or {}).get("status") != "approved"]
    if unapproved:
        draft_reasons.append(f"genera not approved: {', '.join(unapproved)}")
    if (t.get("_meta") or {}).get("status") != "approved":
        draft_reasons.append(f"poster/i18n/{lang}.yaml is not approved")

    css_template = jinja2.Template((POSTER / "templates" / "poster.css").read_text(encoding="utf-8"))
    css = css_template.render(
        font_faces=font_faces(tmp),
        # Bleed is laid out in A3 units, then scaled; divide so it prints as bleed_mm.
        bleed_css_mm=f"{bleed_mm / scale:.4f}",
    )

    ed = config["edition"]
    ctx = dict(
        lang=lang,
        region=region,
        t=t,
        css=css,
        genera=genera,
        groups=groups_file["groups"],
        route_ids=groups_file["routes"],
        used_groups=used_groups,
        icons=icons,
        credits=image_credits(region),
        author=config["author"],
        version_line=t["footer"]["version"].format(
            version=ed["version"], year=ed["year"], records_up_to=ed["records_up_to"]),
        qr_svg=qr_svg(sources_url(config, region, lang)),
        draft_reasons=draft_reasons,
    )
    return ctx, draft_reasons


def font_faces(tmp: Path) -> str:
    """@font-face rules for static font instances, inlined as data URIs.

    Chromium writes variable fonts into PDFs as Type 3 fonts (no embedded font
    program), which print preflight rejects. Static instances are embedded as
    ordinary TrueType subsets. Data URIs because Chromium treats every file://
    URL as its own origin and blocks cross-origin font loads.
    """
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    rules = []
    for family, style, weight, src, axes in FONT_INSTANCES:
        out = tmp / f"{Path(src).stem.split('[')[0]}-{style}-{weight}.ttf"
        if not out.exists() or out.stat().st_mtime < (ROOT / "fonts" / src).stat().st_mtime:
            font = TTFont(ROOT / "fonts" / src)
            instantiateVariableFont(font, axes, inplace=True, updateFontNames=True)
            font.save(out)
        rules.append(
            f'@font-face {{ font-family: "{family}"; font-style: {style}; font-weight: {weight}; '
            f'src: url("{_data_uri(out, "font/ttf")}") format("truetype"); }}'
        )
    return "\n".join(rules)


def _data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _downscale(src: Path, tmp: Path) -> Path:
    out = tmp / f"preview_{src.stem}.jpg"
    with Image.open(src) as im:
        im = im.convert("RGB")
        im.thumbnail((PREVIEW_MAX_PX, PREVIEW_MAX_PX))
        im.save(out, "JPEG", quality=80)
    return out


def render_html(ctx: dict, out: Path) -> Path:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(POSTER / "templates"),
        autoescape=jinja2.select_autoescape(["html", "j2"]),
        undefined=jinja2.StrictUndefined,
    )
    html = env.get_template("poster.html.j2").render(**ctx)
    out.write_text(html, encoding="utf-8")
    return out


# --------------------------------------------------------------------- render

OVERFLOW_JS = """
() => {
  const bad = [];
  for (const el of document.querySelectorAll('.fit, .cell, footer, .footer-cols > section')) {
    if (el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1) {
      bad.push((el.id || el.className || el.tagName) + ': ' + el.scrollWidth + 'x' + el.scrollHeight
               + ' in ' + el.clientWidth + 'x' + el.clientHeight);
    }
  }
  const h1 = document.querySelector('h1');
  const lh = parseFloat(getComputedStyle(h1).lineHeight);
  if (h1.getBoundingClientRect().height > lh * 1.5) bad.push('title wraps to more than one line');
  return bad;
}
"""


def _launch(p):
    exe = os.environ.get("CHROMIUM_EXECUTABLE")
    return p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()


def render_pdf(html: Path, pdf: Path, page_w_mm: float, page_h_mm: float, scale: float) -> list[str]:
    with sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_page()
        page.goto(html.as_uri())
        page.evaluate("document.fonts.ready")
        problems = page.evaluate(OVERFLOW_JS)
        page.pdf(
            path=str(pdf),
            width=f"{page_w_mm}mm",
            height=f"{page_h_mm}mm",
            print_background=True,
            scale=scale,
            margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
        )
        browser.close()
    return problems


def render_png(html: Path, png: Path, width_px: int = 1200) -> None:
    """Preview image of the trimmed A3 layout, width_px wide."""
    css_px_per_mm = 96 / 25.4
    w, h = A3_MM[0] * css_px_per_mm, A3_MM[1] * css_px_per_mm
    with sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_page(viewport={"width": math.ceil(w), "height": math.ceil(h)},
                                device_scale_factor=width_px / w)
        page.goto(html.as_uri())
        page.evaluate("document.fonts.ready")
        page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": w, "height": h})
        browser.close()


def finish_pdf(pdf: Path, trim_w_mm: float, trim_h_mm: float, bleed_mm: float,
               title: str, author: str) -> None:
    """Set TrimBox/BleedBox and metadata; verify one page and embedded fonts."""
    with pikepdf.open(pdf, allow_overwriting_input=True) as doc:
        if len(doc.pages) != 1:
            raise SystemExit(f"{pdf.name}: expected 1 page, got {len(doc.pages)} (layout overflows the page)")
        page = doc.pages[0]
        mb = [float(v) for v in page.mediabox]
        b = bleed_mm * MM_TO_PT
        trim = [mb[0] + b, mb[1] + b, mb[0] + b + trim_w_mm * MM_TO_PT, mb[1] + b + trim_h_mm * MM_TO_PT]
        if abs(trim[2] + b - mb[2]) > 1 or abs(trim[3] + b - mb[3]) > 1:
            raise SystemExit(f"{pdf.name}: media box {mb} does not match trim + bleed")
        page.obj["/TrimBox"] = pikepdf.Array(trim)
        page.obj["/BleedBox"] = pikepdf.Array(mb)
        with doc.open_metadata() as meta:
            meta["dc:title"] = title
            meta["dc:creator"] = [author]
        _check_fonts_embedded(doc, pdf.name)
        doc.save(pdf)


def _check_fonts_embedded(doc: pikepdf.Pdf, name: str) -> None:
    missing, foreign = [], []
    for page in doc.pages:
        fonts = (page.obj.get("/Resources") or {}).get("/Font") or {}
        for key, font in fonts.items():
            base = str(font.get("/BaseFont", "")).lstrip("/")
            base = base.split("+", 1)[-1]  # drop the subset tag "ABCDEF+"
            if not base.startswith(ALLOWED_FONT_PREFIXES):
                foreign.append(base)
            descs = [font]
            if "/DescendantFonts" in font:
                descs = list(font["/DescendantFonts"])
            for d in descs:
                fd = d.get("/FontDescriptor")
                if fd is None or not any(k in fd for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                    missing.append(str(font.get("/BaseFont", key)))
    if missing:
        raise SystemExit(f"{name}: fonts not embedded: {', '.join(missing)}")
    if foreign:
        raise SystemExit(f"{name}: unexpected fonts (a font failed to load?): {', '.join(sorted(set(foreign)))}")


# ----------------------------------------------------------------------- main


def main() -> None:
    ap = argparse.ArgumentParser(description="Build a poster PDF and previews.")
    ap.add_argument("--region", required=True)
    ap.add_argument("--lang", required=True, choices=["en", "de", "fr"])
    ap.add_argument("--size", default="A2", choices=list(SIZES))
    ap.add_argument("--bleed", action="store_true", help=f"add {BLEED_MM:g} mm bleed on every side")
    ap.add_argument("--no-preview", action="store_true", help="skip the low-resolution outputs")
    args = ap.parse_args()

    scale = SIZES[args.size]
    trim_w, trim_h = A3_MM[0] * scale, A3_MM[1] * scale
    bleed = BLEED_MM if args.bleed else 0.0
    tmp = BUILD / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)

    stem = f"{args.region}_{args.lang}"
    config = load_poster_config()
    title_for_meta = load_i18n(args.lang)["regions"][args.region]["title"]

    # Images: licence and attribution must be in order before anything is rendered.
    report = check_images([args.region])
    for w in report.warnings:
        print(f"image warning: {w}")
    if report.errors:
        for e in report.errors:
            print(f"IMAGE ERROR: {e}")
        raise SystemExit("Image check failed; see scripts/check_images.py. Nothing was built.")

    # References: structure only (keys exist, evidence well-formed). DOIs are
    # verified online by scripts/check_references.py / check_all.py.
    refs = check_references(offline=True, regions=[args.region])
    if refs.errors:
        for e in refs.errors:
            print(f"REFERENCE ERROR: {e}")
        raise SystemExit("Reference check failed; see scripts/check_references.py. Nothing was built.")

    # Print PDF
    ctx, draft = build_context(args.region, args.lang, bleed, scale, preview=False, tmp=tmp)
    html = render_html(ctx, tmp / f"{stem}_{args.size}.html")
    pdf = BUILD / f"{stem}_{args.size}{'_bleed' if args.bleed else ''}.pdf"
    problems = render_pdf(html, pdf, trim_w + 2 * bleed, trim_h + 2 * bleed, scale)
    finish_pdf(pdf, trim_w, trim_h, bleed, title_for_meta, config["author"]["name"])
    print(f"wrote {pdf.relative_to(ROOT)}  ({trim_w:.0f} x {trim_h:.0f} mm trim, bleed {bleed:g} mm)")

    # Low-resolution outputs: A3, no bleed, downscaled images
    if not args.no_preview:
        pctx, _ = build_context(args.region, args.lang, 0.0, 1.0, preview=True, tmp=tmp)
        phtml = render_html(pctx, tmp / f"{stem}_preview.html")
        ppdf = BUILD / f"{stem}_preview.pdf"
        render_pdf(phtml, ppdf, *A3_MM, 1.0)
        finish_pdf(ppdf, *A3_MM, 0.0, title_for_meta, config["author"]["name"])
        png = BUILD / f"{stem}_preview.png"
        render_png(phtml, png)
        print(f"wrote {ppdf.relative_to(ROOT)}, {png.relative_to(ROOT)}")

    if problems:
        print("\nLAYOUT PROBLEMS (text does not fit):")
        for p in problems:
            print(f"  - {p}")
    if draft:
        print("\nDRAFT build, marked on the poster:")
        for r in draft:
            print(f"  - {r}")
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
