# Toxic Microalgae posters

Printable wall posters showing the potentially toxic microalgae of a region.
The first poster covers the **Mediterranean**. Planned: Caribbean/Florida, US
Pacific coast, North Sea/Baltic.

This repository holds everything needed to produce and maintain the posters:

1. the poster template and a reproducible build to a print-ready PDF,
2. the species data, with the scientific references behind every entry,
3. the images, with licence and attribution metadata for every file,
4. a generated "sources and credits" page, linked from the poster by QR code.

> **Status:** early setup. The layout renders with placeholder images and
> draft data. Nothing in `data/regions/` has been scientifically reviewed yet.

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/) and Git LFS.

```bash
git lfs install
uv sync                                  # installs pinned Python dependencies
uv run playwright install chromium       # once: downloads the matching Chromium
uv run python scripts/build_poster.py --region mediterranean --lang en --size A2 --bleed
```

Output goes to `build/` (git-ignored):

| File | What it is |
|---|---|
| `build/<region>_<lang>_<size>[_bleed].pdf` | Print PDF, fonts embedded, TrimBox/BleedBox set |
| `build/<region>_<lang>_<size>_preview.png` | Low-resolution preview |
| `build/<region>_<lang>_preview.pdf` | Low-resolution PDF (free version for teachers) |

Options: `--size A3|A2`, `--lang en|de|fr`, `--bleed` (adds 3 mm on every side),
`--no-preview`. To use a Chromium binary other than the one Playwright installed,
set `CHROMIUM_EXECUTABLE=/path/to/chrome`.

### What the build checks

The build stops with an error if:

* any text box overflows (genus cells, footer columns), or the title wraps;
* the PDF has more than one page;
* any font in the PDF is not embedded, or is not Inter / Space Grotesk (a
  fallback font means a font failed to load).

A build is marked **DRAFT** on the poster (and the reasons printed) while the
sources URL is a placeholder, any genus is not `review.status: approved`, or the
language file is not `_meta.status: approved`.

## Why Playwright (headless Chromium) and not WeasyPrint

* The layout is a CSS grid (3 × 3 genus cells, three-column footer). Chromium
  implements CSS grid and flexbox completely; WeasyPrint's grid support is recent
  and partial.
* What you see when you open the template in a browser is what ends up in the
  PDF, which makes design iterations fast. The same engine renders the PNG preview.
* Chromium embeds and subsets fonts in the PDF. One catch: it writes *variable*
  fonts as Type 3 fonts without an embedded font program, which print preflight
  rejects. The build therefore cuts static instances (fixed weights) from the
  variable fonts with `fontTools` and uses only those. Only the weights listed in
  `FONT_INSTANCES` in `build_poster.py` exist; add one there before using a new
  weight in the CSS.

Known gaps and how the build handles them:

* Chromium does not write PDF **TrimBox/BleedBox**. `build_poster.py`
  post-processes the PDF with `pikepdf` to add them, so a print-on-demand
  provider knows where to cut.
* The PDF is **RGB**. Most print-on-demand services accept RGB PDFs and convert
  themselves; check with the provider before the first order.

Reproducibility: Python, all packages and the Playwright version (and with it the
Chromium build) are pinned in `pyproject.toml` / `uv.lock`. Fonts are stored in
the repository, never fetched at build time.

## Sizes

The layout is designed once in A3 millimetres (297 × 420 mm). A2 (420 × 594 mm)
is an exact √2 scale of A3, so `--size A2` scales the whole layout uniformly:
type, images and spacing keep their proportions. Bleed stays 3 mm at both sizes.

## Repository layout

```
data/
  regions/<region>.yaml      genera, species, toxins, routes, evidence, image ids
  references.bib             every reference, with DOI where one exists
  toxin_groups.yaml          label, colour, greyscale pattern per toxin group
images/
  originals/                 source files as received (Git LFS)
  processed/                 cropped / colour-matched versions used in print (Git LFS)
  images.yaml                creator, source URL, licence, attribution, changes
icons/                       exposure-route icons (SVG)
fonts/                       Space Grotesk, Inter (SIL OFL 1.1)
poster/
  config.yaml                poster-wide settings (author, website, sources URL, version)
  templates/                 HTML/CSS poster template
  i18n/                      en.yaml, de.yaml, fr.yaml: all poster text
web/templates/               HTML/CSS template of the sources and credits page
scripts/                     build and check scripts
tests/                       pytest suite
build/                       output (git-ignored)
```

## Sources and credits web page

The QR code on the poster points to a page with the evidence for every genus,
the full references and the image credits. It is generated from the same data
as the poster:

```bash
uv run python scripts/build_web.py --region mediterranean          # en, de, fr
```

This writes `build/web/<region>/<lang>/index.html`. Each page is one
self-contained HTML file: inline CSS, system fonts, no scripts, no external
requests, no tracking. Upload the `build/web/` folder to any static host so
that the path matches `sources_url` in `poster/config.yaml`
(`.../{region}/{lang}/`).

* Evidence notes from `data/regions/<region>.yaml` are shown in English on all
  language versions; the page says so.
* References are listed only if a genus or species note cites them, formatted
  from `data/references.bib` with a DOI link.
* Draft pages (same rules as the poster) show a banner and carry
  `noindex`, so search engines do not pick them up.
* `make_qr.py --region R --lang L` writes the QR code on its own as SVG; the
  poster build embeds it directly.

## Scientific rules for the data

* Toxicity is often species- or strain-specific. Poster wording stays at
  **"potentially toxic"**, never implying a whole genus is toxic.
* Every genus has two separate evidence lists in `data/regions/<region>.yaml`:
  `presence_evidence` (the taxon occurs in the region) and `toxin_evidence`
  (strains or populations **from the region** produce the toxin; each item
  needs a `locality`). Evidence from elsewhere does not count for the second.
* `med_toxin_evidence` is `unreviewed | confirmed | weak | missing`. Weak or
  missing evidence is reported for the author's decision.
* Names follow WoRMS; the IOC-UNESCO Taxonomic Reference List of Harmful Micro
  Algae (part of WoRMS) is the starting point for toxicity references.

### Adding a reference

Never type a reference by hand. Add it from its DOI record:

```bash
uv run python scripts/add_reference.py --doi 10.xxxx/yyyy            # writes the BibTeX entry
uv run python scripts/add_reference.py --doi 10.xxxx/yyyy --dry-run  # just show it
```

Database records without DOI (HAEDAT events, OBIS queries) use `--misc` with
`--key --title --author --year --url` (see the script's help). Then cite the key
in the region file, e.g.

```yaml
toxin_evidence:
  - {ref: someone2010toxin, kind: paper, taxa: [Alexandrium minutum],
     locality: "Gulf of Trieste", note: "HPLC on cultured strains"}
```

### Checks

| Command | What it checks | Network |
|---|---|---|
| `scripts/check_taxonomy.py` | every name is accepted in WoRMS; genus AphiaIDs match (`--write-ids` fills them; `--toxicology-sources` lists the IOC-UNESCO toxicology references WoRMS holds, as a research aid, in `build/`) | WoRMS |
| `scripts/check_references.py` | every DOI resolves; title, first author and year match the Crossref (or doi.org) record; retractions/withdrawals fail, corrections and expressions of concern are flagged; evidence cites existing keys | Crossref, doi.org |
| `scripts/check_images.py` | licences, attribution, resolution (see below) | none |
| `scripts/check_all.py` | all three | yes |

`build_poster.py` runs the image check and the offline part of the reference
check itself; run `check_all.py` before building an edition for print.
Responses from WoRMS and Crossref are cached in `.cache/` for 30 days
(`--refresh` ignores the cache).

## Images

Allowed, in order of preference:

1. own illustrations or micrographs (`licence: own work`);
2. CC0 or public domain (e.g. US government agencies);
3. CC BY; CC BY-SA only after an explicit decision (`share_alike_approved: true`),
   because share-alike may extend to the poster.

Not allowed: CC BY-NC, CC BY-ND, all rights reserved, GFDL-only, unknown or
missing licences, and any image from the author's IAEA work.

### Adding an image

1. Put the file as received in `images/originals/`, the cropped/colour-matched
   version in `images/processed/` (both go to Git LFS automatically).
2. Add an entry to `images/images.yaml` (the field list is at the top of that
   file): creator, source URL, licence as stated at the source, exact
   attribution line, retrieval date, changes made.
3. Set `image: <id>` on the genus in `data/regions/<region>.yaml`.
4. Run `uv run python scripts/check_images.py`.

Genera without an image get a neutral "image to come" placeholder (drawn in CSS).

### What `check_images.py` enforces

* **Errors** (the build refuses to run): image id missing from `images.yaml`;
  licence not allowed; CC BY-SA without `share_alike_approved`; missing
  attribution, creator, source URL, retrieval date or changes note; IAEA source;
  file missing or still a Git LFS pointer.
* **Warnings:** resolution below 300 dpi at A2 (an error with `--strict`);
  unused entries; files without an entry.

Print quality: the image slot is 85.7 × 53.1 mm at A3, 121 × 75 mm at A2, so an
image needs at least **1431 × 887 px** (300 dpi at A2, after cropping to the
slot's 1.61:1 shape). The poster footer prints the `attribution` lines
automatically.

## Licences

* **Code** (scripts, generators, templates as code): MIT, see `LICENSE`.
* **Poster designs, text, translations and curated data:** © Kristof Möller,
  all rights reserved.
* **Images:** each under its own licence, recorded in `images/images.yaml`.
* **Fonts:** SIL Open Font License 1.1, see `fonts/*/OFL.txt`.

## To do

- [ ] **Sources page URL.** The sources and credits page will live on the
      author's website. Until the URL is known, `poster/config.yaml` holds a
      placeholder and builds are marked as drafts. Once known: set the URL,
      set `sources_url_is_placeholder: false`, upload `build/web/`, and scan
      the printed QR code once to check it opens the right page.
- [ ] Own illustrations / micrographs to replace placeholders.
- [ ] Confirm print-on-demand provider specs (bleed, RGB vs CMYK, crop marks).
