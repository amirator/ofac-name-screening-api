from pathlib import Path

from screening.readme import render

ROOT = Path(__file__).resolve().parents[1]


def test_readme_matches_generated_numbers():
    assert (ROOT / "README.md").read_text(encoding="utf-8") == render(), "run: make readme"
