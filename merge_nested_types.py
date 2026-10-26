"""
Fusion centralisée des types imbriqués trouvés dans toutes les classes.
Crée des CSVs globaux avec déduplication et traçabilité.
"""

import os
import json
import pandas as pd
from pathlib import Path
from config import CLASSES, RESULTS_DIR


PRIMARY_CLASSES = set(CLASSES.keys())


def merge_nested_types_from_classes():
    """
    Fusion des types imbriqués découverts dans TOUTES les classes principales.

    Stratégie:
    1. Pour chaque classe principale (Airport, Hotel, etc.)
    2. Chercher tous les CSVs *_nested.csv
    3. Fusionner par type avec déduplication par subject
    4. Garder la traçabilité (sources)
    """
    print("=" * 70)
    print("FUSION CENTRALISÉE DES TYPES IMBRIQUÉS")
    print("=" * 70)

    merged_dir = os.path.join(RESULTS_DIR, "ALL_TYPES")
    os.makedirs(merged_dir, exist_ok=True)

    global_types = {}  # type_name -> { subject -> row_data }
    type_sources = {}  # type_name -> set of classes where found

    print(f"\n📂 Parcours des classes principales...")

    for primary_class in sorted(PRIMARY_CLASSES):
        class_results_dir = os.path.join(RESULTS_DIR, primary_class)

        if not os.path.exists(class_results_dir):
            print(f"⚠️  {primary_class}: résultats manquants")
            continue

        print(f"\n  📁 {primary_class}")

        # Chercher tous les CSVs _nested.csv
        csv_files = list(Path(class_results_dir).glob("*_nested.csv"))

        if not csv_files:
            print(f"     ℹ️  Aucun type imbriqué trouvé")
            continue

        for csv_file in csv_files:
            type_name = csv_file.stem.replace("_nested", "")
            print(f"     ├─ {type_name}: ", end="", flush=True)

            try:
                # Charger le CSV
                df = pd.read_csv(csv_file, index_col="subject")
                print(f"{len(df):,} entités")

                # Initialiser la structure type si nécessaire
                if type_name not in global_types:
                    global_types[type_name] = {}
                    type_sources[type_name] = set()

                # Ajouter la source
                type_sources[type_name].add(primary_class)

                # Fusionner les entités
                for subject, row in df.iterrows():
                    if subject not in global_types[type_name]:
                        # Nouvelle entité
                        global_types[type_name][subject] = {
                            "properties": dict(row),
                            "sources": {primary_class},
                            "first_found_in": primary_class,
                        }
                    else:
                        # Entité existante : fusionner les propriétés
                        existing = global_types[type_name][subject]
                        existing["sources"].add(primary_class)

                        # Fusionner les propriétés (garder les 2 versions)
                        for col, val in row.items():
                            if pd.isna(val):
                                continue

                            col_key = f"{col}_{primary_class}"
                            if col_key not in existing["properties"]:
                                existing["properties"][col_key] = val
                            elif col not in existing["properties"]:
                                existing["properties"][col] = val

            except Exception as e:
                print(f"❌ Erreur: {e}")

    if not global_types:
        print("\n⚠️  Aucun type imbriqué trouvé")
        return False

    # Conversion et sauvegarde
    print(f"\n{'='*70}")
    print(f"📊 Sauvegarde des {len(global_types)} types globaux")
    print(f"{'='*70}")

    manifest = {
        "timestamp": pd.Timestamp.now().isoformat(),
        "primary_classes": len(PRIMARY_CLASSES),
        "total_types": len(global_types),
        "types": {}
    }

    for type_name in sorted(global_types.keys()):
        type_data = global_types[type_name]
        sources = type_sources[type_name]

        # Construire le DataFrame
        rows = []
        for subject, data in type_data.items():
            row = {"subject": subject}
            row.update(data["properties"])
            row["sources"] = ",".join(sorted(sources))
            row["source_count"] = len(sources)
            rows.append(row)

        df = pd.DataFrame(rows).set_index("subject")
        df = df.sort_index()

        # Sauvegarder
        output_path = os.path.join(merged_dir, f"{type_name}_global.csv")
        df.to_csv(output_path)

        manifest["types"][type_name] = {
            "entity_count": len(df),
            "found_in_classes": sorted(list(sources)),
            "file": f"{type_name}_global.csv"
        }

        print(f"  ✅ {type_name:25} {len(df):8,} entités ({len(sources)} sources)")

    # Sauvegarder le manifest
    manifest_path = os.path.join(merged_dir, "manifest.json")
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    print(f"\n✅ Fusion complète")
    print(f"   Répertoire: {merged_dir}")
    print(f"   Manifest: {manifest_path}")
    print(f"   Types uniques: {len(global_types)}")
    print(f"   Total entités (dédupliquées): {sum(len(d) for d in global_types.values()):,}")

    return True


def generate_type_statistics():
    """Génère des statistiques sur les types découverts."""
    merged_dir = os.path.join(RESULTS_DIR, "ALL_TYPES")
    manifest_path = os.path.join(merged_dir, "manifest.json")

    if not os.path.exists(manifest_path):
        print("❌ Manifest non trouvé. Lancez d'abord merge_nested_types_from_classes()")
        return

    with open(manifest_path) as f:
        manifest = json.load(f)

    print("\n" + "=" * 70)
    print("📊 STATISTIQUES DES TYPES DÉCOUVERTS")
    print("=" * 70)

    types_info = manifest["types"]
    sorted_types = sorted(
        types_info.items(),
        key=lambda x: x[1]["entity_count"],
        reverse=True
    )

    print(f"\n🔝 Top 20 types par nombre d'entités:\n")
    for i, (type_name, info) in enumerate(sorted_types[:20], 1):
        count = info["entity_count"]
        sources = info["found_in_classes"]
        print(f"{i:2}. {type_name:30} {count:10,} entités ({len(sources)} sources)")

    print(f"\n📈 Distribution par nombre de sources:\n")
    source_dist = {}
    for type_name, info in types_info.items():
        source_count = len(info["found_in_classes"])
        source_dist[source_count] = source_dist.get(source_count, 0) + 1

    for source_count in sorted(source_dist.keys()):
        count = source_dist[source_count]
        print(f"  {source_count} source{'s' if source_count > 1 else '':1}: {count:3} types")

    # Types trouvés dans plusieurs classes
    print(f"\n🔗 Types trouvés dans PLUSIEURS classes (cross-domain):\n")
    multi_source = [
        (name, info) for name, info in sorted_types
        if len(info["found_in_classes"]) > 1
    ]
    for type_name, info in multi_source[:15]:
        sources = info["found_in_classes"]
        print(f"  {type_name:25} {len(sources):2} sources: {', '.join(sources)}")

    return manifest


if __name__ == "__main__":
    print("🚀 Fusion centralisée WDC - Types imbriqués\n")

    success = merge_nested_types_from_classes()

    if success:
        generate_type_statistics()
        print(f"\n✅ Pipeline de fusion terminé")
    else:
        print(f"\n❌ Erreur lors de la fusion")
