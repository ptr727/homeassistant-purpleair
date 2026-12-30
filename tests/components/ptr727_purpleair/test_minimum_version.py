"""Tests that the stated minimum Home Assistant version is the one CI tests."""

import json
from pathlib import Path

ROOT = Path(__file__).parents[3]
MINIMUM: str = json.loads((ROOT / ".github/ha-test-versions.json").read_text())[
    "minimum"
]


def test_hacs_minimum() -> None:
    """The version the Marketplace enforces is the tested minimum."""
    hacs = json.loads((ROOT / "hacs.json").read_text())
    assert hacs["homeassistant"] == MINIMUM


def test_readme_minimum() -> None:
    """The README badge and requirements state the tested minimum."""
    lines = (ROOT / "README.md").read_text().splitlines()
    release = MINIMUM.removesuffix(".0")
    assert any(f"/Home_Assistant-{MINIMUM}%2B-" in line for line in lines)
    assert f"- Home Assistant {release} or later." in lines
