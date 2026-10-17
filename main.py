import argparse
import os

from config import CLASSES, get_class_config
from download import download_classes
from csets import build_csets
from metrics import compute_metrics, write_global_metrics
from upset_plot import plot_classes
from nested_completeness import compute_nested_completeness


def parse_args():
    parser = argparse.ArgumentParser(
        description="Pipeline complet d'analyse WDC / Schema.org"
    )

    parser.add_argument(
        "--classes",
        nargs="+",
        required=True,
        help="Classes à analyser, ou 'all'"
    )

    parser.add_argument(
        "--k",
        type=int,
        default=15,
        help="Nombre de C-Sets du Top-k"
    )

    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Ne pas télécharger les données WDC"
    )

    parser.add_argument(
        "--skip-csets",
        action="store_true",
        help="Ne pas reconstruire les C-Sets"
    )

    parser.add_argument(
        "--skip-metrics",
        action="store_true",
        help="Ne pas recalculer les métriques"
    )

    parser.add_argument(
        "--skip-upset",
        action="store_true",
        help="Ne pas générer les UpSet plots"
    )

    parser.add_argument(
        "--skip-nested-completeness",
        action="store_true",
        help="Ne pas recalculer la complétude imbriquée"
    )

    parser.add_argument(
        "--skip-classification",
        action="store_true",
        help="Ne pas lancer la classification des domaines par LLM"
    )

    parser.add_argument(
        "--skip-families",
        action="store_true",
        help="Ne pas effectuer l'analyse par famille"
    )

    parser.add_argument(
        "--skip-aqs",
        action="store_true",
        help="Ne pas calculer l'AQS par classe (aqs.py)"
    )

    return parser.parse_args()


def get_selected_classes(class_names):
    if len(class_names) == 1 and class_names[0].lower() == "all":
        return list(CLASSES.keys())

    # Les noms WDC suivent la convention Schema.org_Class_lookup.csv.
    # Une classe non listée est donc configurée dynamiquement.
    for class_name in class_names:
        get_class_config(class_name)

    # Supprime les doublons tout en conservant l'ordre.
    return list(dict.fromkeys(class_names))


def print_step(number, title):
    print("\n" + "=" * 70)
    print(f"ÉTAPE {number} — {title}")
    print("=" * 70)


def run_pipeline(
    class_names,
    k,
    skip_download=False,
    skip_csets=False,
    skip_metrics=False,
    skip_upset=False,
    skip_nested_completeness=False,
    skip_classification=False,
    skip_families=False,
    skip_aqs=False,
):
    print("=" * 70)
    print("PIPELINE WDC / SCHEMA.ORG")
    print("=" * 70)

    print("\nClasses sélectionnées :")
    for class_name in class_names:
        print(f"  - {class_name}")

    print(f"\nTop-k : {k}")

    # Étape 1 : téléchargement
    if not skip_download:
        print_step(1, "TÉLÉCHARGEMENT")
        download_classes(class_names)
    else:
        print("\n[TÉLÉCHARGEMENT IGNORÉ]")

    # Étape 2 : C-Sets
    if not skip_csets:
        print_step(2, "C-SETS ET OCCURRENCES")
        for class_name in class_names:
            print(f"\n[{class_name}] Construction des C-Sets")
            build_csets(class_name)
    else:
        print("\n[CONSTRUCTION DES C-SETS IGNORÉE]")

    # Étape 3 : métriques
    if not skip_metrics:
        print_step(3, "MÉTRIQUES PAR CLASSE")
        for class_name in class_names:
            print(f"\n[{class_name}] Calcul des métriques")
            compute_metrics(class_name, k)
        write_global_metrics(k)
        print("\n[CALCUL DES MÉTRIQUES IGNORÉ]")

    # Étape 4 : UpSet plots
    if not skip_upset:
        print_step(4, "UPSET PLOTS")
        plot_classes(class_names, k)
    else:
        print("\n[GÉNÉRATION DES UPSET PLOTS IGNORÉE]")

    # Étape 5 : complétude imbriquée
    if not skip_nested_completeness:
        print_step(5, "COMPLÉTUDE IMBRIQUÉE")
        compute_nested_completeness(class_names)
    else:
        print("\n[COMPLÉTUDE IMBRIQUÉE IGNORÉE]")

    # Étape 6 : classification des domaines
    if not skip_classification:
        print_step(6, "CLASSIFICATION DES DOMAINES")

        # Import différé pour ne pas charger le module LLM
        # lorsque la classification est désactivée.
        from domain_classification import (
            classify_domains,
            get_classified_path,
        )

        for class_name in class_names:
            classified_path = next(
                (
                    path
                    for path in (
                        get_classified_path(class_name),
                        os.path.join(
                            CLASSES[class_name]["data_dir"],
                            "domain_stats_classified.csv"
                        ),
                        os.path.join(
                            CLASSES[class_name]["data_dir"],
                            f"{class_name}_domain_stats_classified.csv"
                        ),
                    )
                    if os.path.exists(path)
                ),
                None
            )

            if classified_path:
                print(
                    f"\n[{class_name}] Classification déjà présente, "
                    f"ignorée : {classified_path}"
                )
                continue

            print(f"\n[{class_name}] Classification des domaines")
            classify_domains(class_name)
    else:
        print("\n[CLASSIFICATION DES DOMAINES IGNORÉE]")

    # Étape 7 : analyse par famille
    if not skip_families:
        print_step(7, "ANALYSE PAR FAMILLE")

        from domain_families import analyse_classes

        analyse_classes(class_names, k)
    else:
        print("\n[ANALYSE PAR FAMILLE IGNORÉE]")

    # Étape 8 : AQS par classe
    if not skip_aqs:
        print_step(8, "AQS PAR CLASSE")

        from aqs import compute_aqs

        compute_aqs(class_names)
    else:
        print("\n[AQS PAR CLASSE IGNORÉ]")

    print("\n" + "=" * 70)
    print("PIPELINE TERMINÉ")
    print("=" * 70)


def main():
    args = parse_args()

    selected_classes = get_selected_classes(args.classes)

    if args.k <= 0:
        raise ValueError("La valeur de k doit être strictement positive.")

    run_pipeline(
        class_names=selected_classes,
        k=args.k,
        skip_download=args.skip_download,
        skip_csets=args.skip_csets,
        skip_metrics=args.skip_metrics,
        skip_upset=args.skip_upset,
        skip_nested_completeness=args.skip_nested_completeness,
        skip_classification=args.skip_classification,
        skip_families=args.skip_families,
        skip_aqs=args.skip_aqs,
    )


if __name__ == "__main__":
    main()
