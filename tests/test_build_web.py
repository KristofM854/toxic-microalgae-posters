import datetime as dt
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from build_web import format_author, full_reference, render, short_cite, tex_to_html  # noqa: E402
from common import LANGS  # noqa: E402
from refs import load_bib  # noqa: E402

DAY = dt.date(2026, 12, 9)


def test_tex_to_html_accents_italics_and_escaping():
    assert tex_to_html(r"M{\"u}ller") == "Müller"
    assert tex_to_html(r"Mozeti{\v c}") == "Mozetič"
    assert tex_to_html(r"\textit{Alexandrium} \& <b>x</b>") == \
        "<i>Alexandrium</i> &amp; &lt;b&gt;x&lt;/b&gt;"


def test_author_formatting():
    assert format_author("Zmerli Triki, Habiba") == "Zmerli Triki H"
    assert format_author("Kooistra, Wiebe H. C. F.") == "Kooistra WHCF"
    assert format_author("{IOC-ICES-PICES HAEDAT}") == "IOC-ICES-PICES HAEDAT"


def test_short_cite():
    assert short_cite({"author": "Hess, P.", "year": "2013"}) == "Hess 2013"
    assert short_cite({"author": "Abadie, E. and Hess, P.", "year": "2015"}) == "Abadie &amp; Hess 2015"
    assert short_cite({"author": "A, B. and C, D. and E, F.", "year": "2020"}) == "A et al. 2020"


def test_full_reference_links_doi():
    html = full_reference({"author": "Hess, P.", "year": "2013", "title": "T",
                           "journal": "Toxicon", "volume": "75", "pages": "16--26",
                           "doi": "10.1016/j.toxicon.2013.05.001"})
    assert "Hess P (2013). T. <i>Toxicon</i> 75, 16–26." in html
    assert 'href="https://doi.org/10.1016/j.toxicon.2013.05.001"' in html


@pytest.mark.parametrize("lang", LANGS)
def test_page_renders_self_contained(lang):
    html, reasons = render("mediterranean", lang, DAY)
    assert f'<html lang="{lang}">' in html
    # No external resources: only links (<a href>) may point outside the page.
    assert not re.search(r"<(script|link|img|iframe)\b", html)
    assert "@import" not in html and "url(" not in html
    # Draft builds are marked and kept out of search engines.
    if reasons:
        assert 'class="draft"' in html and 'content="noindex"' in html


def test_every_citation_resolves_to_a_listed_reference():
    html, _ = render("mediterranean", "en", DAY)
    targets = set(re.findall(r'href="#ref-([^"]+)"', html))
    listed = set(re.findall(r'<li id="ref-([^"]+)"', html))
    assert targets and targets == listed
    assert listed <= set(load_bib())
