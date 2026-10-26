#!/usr/bin/env python3
"""
GUIDE D'EXÉCUTION - Pipeline WDC Multi-Niveaux
================================================

Ce script vous guide à travers chaque étape du pipeline.
Exécutez-le et répondez aux questions.
"""

import subprocess
import sys
import os
from pathlib import Path


def ask_yes_no(question):
    """Demande confirmation utilisateur."""
    while True:
        response = input(f"\n❓ {question} (y/n): ").strip().lower()
        if response in ("y", "yes"):
            return True
        elif response in ("n", "no"):
            return False
        print("  Veuillez répondre 'y' ou 'n'")


def run_step(title, cmd, description=""):
    """Exécute une étape avec affichage."""
    print(f"\n{'='*70}")
    print(f"▶️  ÉTAPE: {title}")
    print(f"{'='*70}")
    if description:
        print(f"\n📝 {description}\n")

    print(f"Commande: {cmd}\n")

    if ask_yes_no(f"Lancer '{title}' ?"):
        try:
            result = subprocess.run(cmd, shell=True, check=True)
            print(f"\n✅ {title} - Succès")
            return True
        except subprocess.CalledProcessError:
            print(f"\n❌ {title} - Erreur")
            if ask_yes_no("Continuer quand même ?"):
                return True
            return False
    else:
        print(f"⏭️  Étape ignorée")
        return True


def check_prerequisites():
    """Vérifie les prérequis."""
    print("=" * 70)
    print("✓ VÉRIFICATION DES PRÉREQUIS")
    print("=" * 70)

    required_files = [
        "config.py",
        "download.py",
        "extraction.py",
        "discover_wdc_classes.py",
        "merge_nested_types.py"
    ]

    missing = []
    for file in required_files:
        if not os.path.exists(file):
            missing.append(file)

    if missing:
        print(f"\n❌ Fichiers manquants:")
        for f in missing:
            print(f"   - {f}")
        return False

    print(f"\n✅ Tous les fichiers de base sont présents")
    return True


def main():
    print("\n")
    print("╔" + "=" * 68 + "╗")
    print("║" + " " * 15 + "PIPELINE WDC MULTI-NIVEAUX - GUIDE D'EXÉCUTION" + " " * 6 + "║")
    print("╚" + "=" * 68 + "╝")

    # Prérequis
    if not check_prerequisites():
        print("\n❌ Prérequis manquants. Arrêt.")
        return False

    print("\n" + "=" * 70)
    print("📋 RÉSUMÉ DU PIPELINE")
    print("=" * 70)
    print("""
    1️⃣  DÉCOUVERTE
        Scrape le site WDC pour récupérer TOUTES les classes disponibles
        → Génère: config_all_classes.py

    2️⃣  TÉLÉCHARGEMENT
        Télécharge tous les fichiers WDC pour toutes les classes
        ⚠️  Peut être très gros (plusieurs TB)
        → Génère: WDC_Analysis/data/{ClassName}/

    3️⃣  EXTRACTION MULTI-NIVEAUX (Classes principales)
        Pour Airport, Hotel, Restaurant, etc.
        Capture Airport + Airline + Organization + Person + ...
        → Génère: WDC_Analysis/results/{ClassName}/*_nested.csv

    4️⃣  EXTRACTION STANDARD (Classes secondaires)
        Pour les classes découvertes automatiquement
        → Génère: WDC_Analysis/results/{ClassName}/

    5️⃣  FUSION CENTRALISÉE
        Consolide tous les types imbriqués
        Crée Airline_global.csv = Airline (Airport + Hotel + Restaurant + ...)
        → Génère: WDC_Analysis/results/ALL_TYPES/
    """)

    # Pipeline
    steps = [
        {
            "title": "Découverte des classes WDC",
            "cmd": "python discover_wdc_classes.py",
            "description": "Scrape le site WDC pour obtenir toutes les classes disponibles"
        },
        {
            "title": "Téléchargement de TOUTES les classes",
            "cmd": "python download.py --classes all",
            "description": "⚠️  ATTENTION: Cela peut prendre TRÈS longtemps et consommer beaucoup d'espace disque"
        },
        {
            "title": "Extraction multi-niveaux (classes principales)",
            "cmd": "python extraction.py --classes all --nested",
            "description": "Extrait chaque classe + capture les types imbriqués"
        },
        {
            "title": "Fusion centralisée",
            "cmd": "python merge_nested_types.py",
            "description": "Consolide tous les types imbriqués trouvés dans toutes les classes"
        }
    ]

    completed = []
    failed = []

    for i, step in enumerate(steps, 1):
        print(f"\n[{i}/{len(steps)}]", end="")

        if run_step(step["title"], step["cmd"], step["description"]):
            completed.append(step["title"])
        else:
            failed.append(step["title"])
            if not ask_yes_no("Continuer avec l'étape suivante ?"):
                break

    # Résumé
    print(f"\n{'='*70}")
    print("📊 RÉSUMÉ FINAL")
    print(f"{'='*70}")

    print(f"\n✅ Étapes complétées ({len(completed)}/{len(steps)}):")
    for step in completed:
        print(f"   ✓ {step}")

    if failed:
        print(f"\n❌ Étapes échouées:")
        for step in failed:
            print(f"   ✗ {step}")
    else:
        print(f"\n🎉 TOUS LES RÉSULTATS SONT PRÊTS!")
        print(f"   📁 Localisation: WDC_Analysis/results/")
        print(f"   📊 Index centralisé: WDC_Analysis/results/ALL_TYPES/")

    return len(failed) == 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
