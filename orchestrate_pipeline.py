"""
Orchestrateur du pipeline complet WDC.
Gère les téléchargements, extractions et fusions.
"""

import os
import json
import subprocess
import sys
from pathlib import Path
from config import CLASSES, RESULTS_DIR


PRIMARY_CLASSES = set(CLASSES.keys())


def run_command(cmd, description):
    """Exécute une commande et affiche le statut."""
    print(f"\n{'='*70}")
    print(f"▶️  {description}")
    print(f"{'='*70}")

    try:
        result = subprocess.run(cmd, check=True, shell=True)
        print(f"✅ {description} - Succès")
        return True
    except subprocess.CalledProcessError as e:
        print(f"❌ {description} - Erreur code {e.returncode}")
        return False


def download_all_classes(all_classes):
    """Télécharge toutes les classes WDC."""
    classes_str = " ".join(all_classes)
    return run_command(
        f"python download.py --classes {classes_str}",
        f"Téléchargement de {len(all_classes)} classes"
    )


def extract_primary_classes_nested():
    """
    Extraction multi-niveaux pour les classes principales.
    Capture les types imbriqués (Airline dans Airport, etc.)
    """
    classes_str = " ".join(PRIMARY_CLASSES)
    return run_command(
        f"python extraction.py --classes {classes_str} --nested",
        f"Extraction multi-niveaux des {len(PRIMARY_CLASSES)} classes principales"
    )


def extract_secondary_classes():
    """
    Extraction standard pour les classes découvertes automatiquement.
    """
    secondary = [
        cls for cls in ALL_DISCOVERED_CLASSES
        if cls not in PRIMARY_CLASSES
    ]

    if not secondary:
        print("✅ Aucune classe secondaire à extraire")
        return True

    classes_str = " ".join(secondary)
    return run_command(
        f"python extraction.py --classes {classes_str} --db",
        f"Extraction de {len(secondary)} classes secondaires"
    )


def merge_nested_types():
    """
    Fusion des types imbriqués découverts dans TOUTES les classes principales.
    Crée des CSVs globaux par type.
    """
    print(f"\n{'='*70}")
    print("▶️  Fusion des types imbriqués")
    print(f"{'='*70}")

    merged_dir = os.path.join(RESULTS_DIR, "ALL_TYPES")
    os.makedirs(merged_dir, exist_ok=True)

    import pandas as pd

    global_types = {}

    # Parcourir tous les résultats des classes principales
    for primary_class in PRIMARY_CLASSES:
        class_results_dir = os.path.join(RESULTS_DIR, primary_class)

        if not os.path.exists(class_results_dir):
            print(f"⚠️  Résultats manquants pour {primary_class}")
            continue

        print(f"\n📂 Traitement de {primary_class}...")

        # Chercher tous les CSVs _nested.csv
        for csv_file in Path(class_results_dir).glob("*_nested.csv"):
            type_name = csv_file.stem.replace("_nested", "")

            # Charger le CSV
            try:
                df = pd.read_csv(csv_file, index_col="subject")
                print(f"  ├─ {type_name}: {len(df):,} entités")

                # Fusionner dans global_types
                if type_name not in global_types:
                    global_types[type_name] = df
                else:
                    # Dédupliquer et fusionner
                    existing = global_types[type_name]
                    global_types[type_name] = pd.concat(
                        [existing, df]
                    ).drop_duplicates(keep="first")

            except Exception as e:
                print(f"  ❌ Erreur lecture {csv_file}: {e}")

    # Sauvegarder les CSVs globaux
    print(f"\n📊 Sauvegarde des types globaux...")

    for type_name, df in sorted(global_types.items()):
        output_path = os.path.join(merged_dir, f"{type_name}_global.csv")
        df.to_csv(output_path)
        print(f"  ✅ {type_name}: {len(df):,} entités → {output_path}")

    # Créer un manifest
    manifest = {
        "merged_types": {
            type_name: len(df)
            for type_name, df in global_types.items()
        },
        "total_unique_types": len(global_types)
    }

    manifest_path = os.path.join(merged_dir, "manifest.json")
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    print(f"\n✅ Fusion terminée: {len(global_types)} types uniques")
    print(f"   Manifest: {manifest_path}")

    return True


def generate_pipeline_report():
    """Génère un rapport de synthèse du pipeline."""
    print(f"\n{'='*70}")
    print("📋 RAPPORT FINAL")
    print(f"{'='*70}")

    report = {
        "primary_classes": len(PRIMARY_CLASSES),
        "secondary_classes": len([
            c for c in ALL_DISCOVERED_CLASSES
            if c not in PRIMARY_CLASSES
        ]),
        "total_classes": len(ALL_DISCOVERED_CLASSES),
        "primary_classes_list": sorted(PRIMARY_CLASSES),
    }

    report_path = os.path.join(RESULTS_DIR, "pipeline_report.json")
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2)

    for key, value in report.items():
        if isinstance(value, list):
            print(f"  {key}: {len(value)} éléments")
        else:
            print(f"  {key}: {value}")

    print(f"\n✅ Rapport: {report_path}")


def main():
    print("=" * 70)
    print("PIPELINE WDC COMPLET")
    print("=" * 70)
    print(f"Classes principales: {len(PRIMARY_CLASSES)}")
    print(f"Découverte automatique: {len(ALL_DISCOVERED_CLASSES)}")

    steps = [
        ("Découverte automatique", lambda: run_command(
            "python discover_wdc_classes.py",
            "Découverte des classes WDC"
        )),
        ("Téléchargement", lambda: download_all_classes(ALL_DISCOVERED_CLASSES)),
        ("Extraction multi-niveaux", extract_primary_classes_nested),
        ("Extraction secondaires", extract_secondary_classes),
        ("Fusion des types", merge_nested_types),
        ("Rapport final", generate_pipeline_report),
    ]

    completed = []
    failed = []

    for step_name, step_func in steps:
        if step_func():
            completed.append(step_name)
        else:
            failed.append(step_name)
            print(f"\n⚠️  Pipeline interrompu à l'étape: {step_name}")
            break

    print(f"\n{'='*70}")
    print("📊 RÉSUMÉ DU PIPELINE")
    print(f"{'='*70}")
    print(f"✅ Étapes complétées: {len(completed)}/{len(steps)}")
    for step in completed:
        print(f"   ✓ {step}")

    if failed:
        print(f"\n❌ Étapes échouées:")
        for step in failed:
            print(f"   ✗ {step}")

    return len(failed) == 0


if __name__ == "__main__":
    # Note: ALL_DISCOVERED_CLASSES devrait être chargé depuis discover_wdc_classes
    # Pour l'instant, on utilise les classes primaires
    ALL_DISCOVERED_CLASSES = list(PRIMARY_CLASSES)

    success = main()
    sys.exit(0 if success else 1)
