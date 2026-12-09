"""Consistency checks for poster text and toxin-group styling."""

from conftest import load_yaml

LANGS = ["en", "de", "fr"]


def _keys(d, prefix=""):
    out = set()
    for k, v in d.items():
        if k == "_meta":
            continue
        path = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out |= _keys(v, path)
        else:
            out.add(path)
    return out


def test_all_languages_have_the_same_keys():
    en = _keys(load_yaml("poster/i18n/en.yaml"))
    for lang in LANGS[1:]:
        other = _keys(load_yaml(f"poster/i18n/{lang}.yaml"))
        assert en - other == set(), f"{lang} is missing keys"
        assert other - en == set(), f"{lang} has extra keys"


def test_every_toxin_group_and_route_has_text():
    groups = load_yaml("data/toxin_groups.yaml")
    for lang in LANGS:
        t = load_yaml(f"poster/i18n/{lang}.yaml")
        for gid in groups["groups"]:
            for field in ("tag", "syndrome_name", "syndrome"):
                assert t["toxin_groups"][gid][field].strip(), (lang, gid, field)
        for route in groups["routes"]:
            assert t["routes"][route].strip(), (lang, route)


def test_never_claims_a_whole_genus_is_toxic():
    # Wording guard: the kicker must keep the "potentially" qualifier.
    words = {"en": "potentially", "de": "potenziell", "fr": "potentiellement"}
    for lang, word in words.items():
        assert word in load_yaml(f"poster/i18n/{lang}.yaml")["kicker"].lower()


def _luminance(hex_colour):
    r, g, b = (int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def test_tag_text_contrast_meets_wcag_aa():
    for gid, g in load_yaml("data/toxin_groups.yaml")["groups"].items():
        a, b = _luminance(g["colour"]), _luminance(g["text_colour"])
        ratio = (max(a, b) + 0.05) / (min(a, b) + 0.05)
        assert ratio >= 4.5, f"{gid}: contrast {ratio:.1f}"


def test_patterns_are_unique_so_greyscale_still_reads():
    groups = load_yaml("data/toxin_groups.yaml")["groups"]
    patterns = [g["pattern"] for g in groups.values()]
    assert len(patterns) == len(set(patterns))
