import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from common import abbreviate, load_i18n, species_html  # noqa: E402

T = load_i18n("en")


def test_abbreviate_keeps_qualifiers():
    assert abbreviate("Alexandrium minutum") == "A. minutum"
    assert abbreviate("Ostreopsis cf. ovata") == "O. cf. ovata"
    assert abbreviate("Pseudo-nitzschia multiseries") == "P. multiseries"


def test_qualifier_is_not_italic():
    html = species_html({"key_species": ["Ostreopsis cf. ovata"], "habitat": "benthic"}, T)
    assert html == '<i>O. <span class="qual">cf.</span> ovata</i> (benthic)'


def test_related_genera_and_status():
    html = species_html({"key_species": [], "related_genera": ["Fukuyoa"],
                         "regional_status": "emerging"}, T)
    assert html == "also <i>Fukuyoa</i>; emerging in the region"


def test_more_species():
    html = species_html({"key_species": ["Pseudo-nitzschia multiseries"], "more_species": True}, T)
    assert html == "<i>P. multiseries</i> and others"
