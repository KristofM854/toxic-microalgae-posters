"""QR code for the sources and credits page.

Usage:  uv run python scripts/make_qr.py --region mediterranean --lang en
Writes build/qr_<region>_<lang>.svg. build_poster.py uses qr_svg() directly.
"""

from __future__ import annotations

import argparse
import io
import sys

import segno

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from common import BUILD, load_poster_config, sources_url  # noqa: E402


def qr_svg(url: str, dark: str = "#0f2f42") -> str:
    """Vector QR code as an inline SVG string (no fixed size; CSS sizes it).

    Error correction level M survives small print defects; quiet zone of
    4 modules is the QR standard minimum.
    """
    qr = segno.make(url, error="m", micro=False)
    buf = io.BytesIO()
    qr.save(buf, kind="svg", dark=dark, light=None, border=4,
            xmldecl=False, svgns=True, omitsize=True)
    return buf.getvalue().decode("utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--region", required=True)
    ap.add_argument("--lang", required=True)
    args = ap.parse_args()
    config = load_poster_config()
    url = sources_url(config, args.region, args.lang)
    BUILD.mkdir(exist_ok=True)
    out = BUILD / f"qr_{args.region}_{args.lang}.svg"
    out.write_text(qr_svg(url), encoding="utf-8")
    note = "  (PLACEHOLDER URL)" if config.get("sources_url_is_placeholder") else ""
    print(f"{out.relative_to(BUILD.parent)} -> {url}{note}")


if __name__ == "__main__":
    main()
