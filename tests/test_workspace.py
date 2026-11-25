"""Starter unit test to verify workspace layout."""

from pathlib import Path


def test_workspace_directories_exist() -> None:
    root = Path(__file__).resolve().parent.parent
    for folder in ["config", "data/raw", "data/processed", "src", "tests", "outputs"]:
        assert (root / folder).exists(), f"Missing expected directory: {folder}"
