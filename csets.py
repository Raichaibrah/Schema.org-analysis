import argparse
import os
import sqlite3
import time
from collections import Counter
from config import CLASSES
from extraction import extract_class_to_db


def save_csets(class_name, cset_counter, total_entities):
    results_dir = CLASSES[class_name]["results_dir"]
    os.makedirs(results_dir, exist_ok=True)

    rows = []

    for cset, count in cset_counter.items():
        rows.append({
            "C-Set": ", ".join(cset),
            "Count": count,
            "Total entities": total_entities,
            "Percentage": (
                count / total_entities * 100
                if total_entities > 0
                else 0
            )
        })

    import pandas as pd

    result_df = pd.DataFrame(
        rows,
        columns=[
            "C-Set",
            "Count",
            "Total entities",
            "Percentage"
        ]
    )

    if not result_df.empty:
        result_df = result_df.sort_values(
            "Count",
            ascending=False
        )

    output_path = os.path.join(results_dir, "csets.csv")
    result_df.to_csv(output_path, index=False)

    return output_path


def save_property_occurrences(
    class_name,
    property_occurrences,
    total_entities
):
    results_dir = CLASSES[class_name]["results_dir"]
    os.makedirs(results_dir, exist_ok=True)

    rows = []

    for prop, occurrences in property_occurrences.items():
        rows.append({
            "Property": prop,
            "Occurrences": occurrences,
            "Entities": total_entities,
            "Completeness": (
                occurrences / total_entities
                if total_entities > 0
                else 0
            ),
            "Completeness (%)": (
                occurrences / total_entities * 100
                if total_entities > 0
                else 0
            )
        })

    import pandas as pd

    result_df = pd.DataFrame(
        rows,
        columns=[
            "Property",
            "Occurrences",
            "Entities",
            "Completeness",
            "Completeness (%)"
        ]
    )

    if not result_df.empty:
        result_df = result_df.sort_values(
            "Occurrences",
            ascending=False
        )

    output_path = os.path.join(
        results_dir,
        "property_occurrences.csv"
    )

    result_df.to_csv(output_path, index=False)

    return output_path


def build_csets(class_name, reset=False):
    """
    Construit les C-Sets sans charger toutes les propriétés
    dans un dictionnaire Python.

    Étapes :
      1. Extraire en deux passes (reprenable) vers SQLite : sujets de la
         classe, puis couples sujet-propriété dédupliqués.
      2. Calculer les C-Sets et les occurrences.
      3. Exporter les deux CSV finaux.
    """
    print("=" * 70)
    print(f"C-SETS : {class_name}", flush=True)

    results_dir = CLASSES[class_name]["results_dir"]
    os.makedirs(results_dir, exist_ok=True)

    start_total = time.perf_counter()

    db_path = extract_class_to_db(class_name, reset=reset)

    print(
        f"Extraction prête en {time.perf_counter() - start_total:.1f} s",
        flush=True
    )

    cset_counter = Counter()
    property_occurrences = Counter()

    conn = sqlite3.connect(db_path)

    try:
        # Tous les sujets typés de la classe (passe 1), y compris ceux
        # sans propriété Schema.org, qui forment le C-Set vide.
        total_entities = conn.execute(
            "SELECT COUNT(*) FROM subject"
        ).fetchone()[0]

        entities_with_properties = conn.execute("""
            SELECT COUNT(DISTINCT subject)
            FROM entity_property
        """).fetchone()[0]

        empty_cset_count = total_entities - entities_with_properties

        if empty_cset_count > 0:
            cset_counter[()] += empty_cset_count

        # Occurrences d'une propriété = sujets distincts qui la possèdent.
        for prop, count in conn.execute("""
            SELECT property, COUNT(*)
            FROM entity_property
            GROUP BY property
        """):
            property_occurrences[prop] = count

        print(
            f"Entités : {total_entities:,} "
            f"(dont {empty_cset_count:,} sans propriété, C-Set vide)",
            flush=True
        )

        # Un C-Set par sujet : propriétés déjà uniques, triées par sujet.
        print("Calcul des C-Sets", flush=True)

        start_csets = time.perf_counter()
        current_subject = None
        current_properties = []

        cursor = conn.execute("""
            SELECT subject, property
            FROM entity_property
            ORDER BY subject, property
        """)

        for subject, prop in cursor:
            if subject != current_subject:
                if current_subject is not None:
                    cset_counter[tuple(current_properties)] += 1

                current_subject = subject
                current_properties = [prop]
            else:
                current_properties.append(prop)

        if current_subject is not None:
            cset_counter[tuple(current_properties)] += 1

        print(
            f"{len(cset_counter):,} C-Sets distincts calculés "
            f"en {time.perf_counter() - start_csets:.1f} s",
            flush=True
        )
    finally:
        conn.close()

    csets_path = save_csets(
        class_name,
        cset_counter,
        total_entities
    )

    properties_path = save_property_occurrences(
        class_name,
        property_occurrences,
        total_entities
    )

    print(f"Entités : {total_entities:,}")
    print(f"C-Sets distincts : {len(cset_counter):,}")
    print(f"C-Sets sauvegardés : {csets_path}")
    print(f"Occurrences sauvegardées : {properties_path}")
    print(f"Base d'état : {db_path}")

    return {
        "entities": total_entities,
        "csets": len(cset_counter),
        "csets_path": csets_path,
        "property_occurrences_path": properties_path,
        "state_db_path": db_path
    }


def build_csets_classes(class_names, reset=False):
    results = {}

    for class_name in class_names:
        results[class_name] = build_csets(class_name, reset=reset)

    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Construction des C-Sets WDC / Schema.org"
    )

    parser.add_argument(
        "--classes",
        nargs="+",
        required=True
    )

    parser.add_argument(
        "--reset",
        action="store_true",
        help="Ignorer l'état d'extraction existant et repartir de zéro"
    )

    args = parser.parse_args()

    if len(args.classes) == 1 and args.classes[0].lower() == "all":
        selected_classes = list(CLASSES.keys())
    else:
        selected_classes = args.classes

    unknown = set(selected_classes) - set(CLASSES)

    if unknown:
        parser.error(
            f"Classes inconnues : {', '.join(sorted(unknown))}"
        )

    build_csets_classes(selected_classes, reset=args.reset)