import datetime as dt
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_images  # noqa: E402

GOOD = {
    "id": "img1",
    "file": "processed/img1.png",
    "original": "originals/img1.png",
    "creator": "Jane Doe",
    "source_url": "https://commons.wikimedia.org/wiki/File:Example.jpg",
    "licence": "CC BY 4.0",
    "licence_url": "https://creativecommons.org/licenses/by/4.0/",
    "attribution": "Jane Doe, CC BY 4.0, cropped",
    "retrieved": dt.date(2026, 12, 9),
    "changes": "cropped",
}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """Fake images/ folder and a one-genus region using image 'img1'."""
    for sub in ("originals", "processed"):
        (tmp_path / sub).mkdir()

    def make(entry=None, size=(1500, 950), pointer=False):
        entry = dict(GOOD, **(entry or {}))
        for key in ("file", "original"):
            p = tmp_path / entry[key]
            if pointer:
                p.write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:x\n")
            else:
                Image.new("RGB", size, "white").save(p)
        monkeypatch.setattr(check_images, "IMAGES", tmp_path)
        monkeypatch.setattr(check_images, "load_images", lambda: {entry["id"]: entry})
        monkeypatch.setattr(check_images, "load_region",
                            lambda r: {"genera": [{"id": "g", "image": "img1"}]})
        return check_images.check(["x"])
    return make


def test_good_entry_passes(setup):
    r = setup()
    assert r.errors == [] and r.warnings == []


@pytest.mark.parametrize("licence", ["CC BY-NC 4.0", "CC BY-ND 4.0", "All rights reserved", "", "unknown"])
def test_disallowed_licences_fail(setup, licence):
    assert any("licence not allowed" in e for e in setup({"licence": licence}).errors)


def test_share_alike_needs_decision(setup):
    r = setup({"licence": "CC BY-SA 4.0"})
    assert any("share_alike_approved" in e for e in r.errors)
    assert setup({"licence": "CC BY-SA 4.0", "share_alike_approved": True}).errors == []


@pytest.mark.parametrize("field", ["attribution", "creator", "changes", "source_url"])
def test_missing_fields_fail(setup, field):
    assert any(field in e for e in setup({field: ""}).errors)


def test_own_work_needs_no_source(setup):
    assert setup({"licence": "own work", "source_url": "", "retrieved": None}).errors == []


def test_iaea_source_is_blocked(setup):
    r = setup({"source_url": "https://www.iaea.org/some/image.jpg"})
    assert any("IAEA" in e for e in r.errors)


def test_lfs_pointer_is_an_error(setup):
    assert any("LFS pointer" in e for e in setup(pointer=True).errors)


def test_low_resolution_warns_by_default(setup):
    r = setup(size=(800, 500))
    assert r.errors == [] and any("dpi" in w for w in r.warnings)


def test_unknown_image_id_fails(monkeypatch):
    monkeypatch.setattr(check_images, "load_images", lambda: {})
    monkeypatch.setattr(check_images, "load_region",
                        lambda r: {"genera": [{"id": "g", "image": "missing"}]})
    assert any("not in images/images.yaml" in e for e in check_images.check(["x"]).errors)


def test_required_pixels_match_brief():
    w, h = check_images.required_pixels()
    assert w >= 1300 and h >= 870
