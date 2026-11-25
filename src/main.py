"""Main entry point for the supermarket basket system."""

import os
from pathlib import Path


def main() -> None:
    project_root = Path(__file__).resolve().parent.parent
    print(f"Project ready at: {project_root}")

    dataset_path = os.path.join(project_root, "data", "raw", "Supermarket_dataset_PAI.csv")
    if not os.path.exists(dataset_path):
        print("WARNING: Dataset not found!")
    else:
        print("Dataset successfully located!")


if __name__ == "__main__":
    main()
