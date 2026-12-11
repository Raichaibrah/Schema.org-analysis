"""Vérifie les sorties des classes configurées et lance l'agrégation des types imbriqués."""

from pathlib import Path

from config import CLASSES, RESULTS_DIR
from aggregate_nested_types import aggregate_nested_types


def main():
    sources = []
    missing = []
    for class_name, settings in sorted(CLASSES.items()):
        nested_dir = Path(settings["results_dir"]) / "nested_by_type"
        if not (nested_dir / "manifest.json").is_file():
            missing.append(class_name)
        else:
            sources.append((class_name, nested_dir))

    if missing:
        raise FileNotFoundError(
            "Nested extraction outputs are missing for: " + ", ".join(missing)
        )
    aggregate_nested_types(sources, Path(RESULTS_DIR) / "ALL_NESTED")


if __name__ == "__main__":
    main()
