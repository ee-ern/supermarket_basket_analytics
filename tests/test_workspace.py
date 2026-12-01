"""Starter unit test to verify workspace layout."""

from pathlib import Path


def test_workspace_directories_exist() -> None:
    root = Path(__file__).resolve().parent.parent
    for folder in [
        "config", "data/raw", "data/processed", "outputs", "docs", "tests/fixtures",
        "src/core", "src/data", "src/db/schema", "src/services", "src/algorithms", "src/ui",
    ]:
        assert (root / folder).exists(), f"Missing expected directory: {folder}"
