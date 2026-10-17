import argparse
import os

import matplotlib.pyplot as plt
import pandas as pd
from upsetplot import UpSet, from_memberships

from config import CLASSES


def load_data(class_name):
    results_dir = CLASSES[class_name]["results_dir"]

    csets_path = os.path.join(
        results_dir,
        "csets.csv"
    )

    properties_path = os.path.join(
        results_dir,
        "property_occurrences.csv"
    )

    if not os.path.exists(csets_path):
        raise FileNotFoundError(
            f"C-Sets absents : {csets_path}"
        )

    if not os.path.exists(properties_path):
        raise FileNotFoundError(
            f"Occurrences absentes : {properties_path}"
        )

    csets_df = pd.read_csv(csets_path)
    properties_df = pd.read_csv(properties_path)

    return csets_df, properties_df


def extract_properties(cset):
    if pd.isna(cset):
        return []

    return [
        prop.strip()
        for prop in str(cset).split(",")
        if prop.strip()
    ]


def plot_upset(class_name, k):
    import os
    import matplotlib.pyplot as plt
    import pandas as pd
    from upsetplot import UpSet, from_memberships
    from config import CLASSES

    # Vérification des paramètres
    if class_name not in CLASSES:
        raise ValueError(
            f"Classe inconnue : {class_name}. "
            f"Classes disponibles : {list(CLASSES.keys())}"
        )

    if not isinstance(k, int) or k <= 0:
        raise ValueError("k doit être un entier strictement positif.")

    # Chargement des résultats
    results_dir = CLASSES[class_name]["results_dir"]
    csets_path = os.path.join(results_dir, "csets.csv")
    properties_path = os.path.join(
        results_dir, "property_occurrences.csv"
    )

    if not os.path.exists(csets_path):
        raise FileNotFoundError(
            f"Fichier introuvable : {csets_path}"
        )

    if not os.path.exists(properties_path):
        raise FileNotFoundError(
            f"Fichier introuvable : {properties_path}"
        )

    csets_df = pd.read_csv(csets_path)
    properties_df = pd.read_csv(properties_path)

    # Vérification des colonnes attendues
    required_cset_columns = {"C-Set", "Count"}
    required_property_columns = {"Property", "Completeness (%)"}

    if not required_cset_columns.issubset(csets_df.columns):
        raise ValueError(
            f"Colonnes manquantes dans csets.csv : "
            f"{required_cset_columns - set(csets_df.columns)}"
        )

    if not required_property_columns.issubset(
        properties_df.columns
    ):
        raise ValueError(
            f"Colonnes manquantes dans property_occurrences.csv : "
            f"{required_property_columns - set(properties_df.columns)}"
        )

    if csets_df.empty:
        raise ValueError(
            f"Aucun C-Set disponible pour la classe {class_name}."
        )

    # Nettoyage et tri des données
    csets_df["Count"] = pd.to_numeric(
        csets_df["Count"], errors="raise"
    )

    csets_df = csets_df.sort_values(
        "Count", ascending=False
    ).reset_index(drop=True)

    total_entities = int(csets_df["Count"].sum())

    if total_entities <= 0:
        raise ValueError(
            "Le nombre total d'entités doit être positif."
        )

    top_k = csets_df.head(k).copy()

    def extract_properties(cset):
        """Transforme un C-Set en liste de propriétés."""
        if pd.isna(cset) or not str(cset).strip():
            return []

        return [
            prop.strip()
            for prop in str(cset).split(",")
            if prop.strip()
        ]

    # Préparation des intersections UpSet
    memberships = []
    percentages = []

    for _, row in top_k.iterrows():
        properties = extract_properties(row["C-Set"])

        # Le C-Set vide est conservé et représenté explicitement.
        # Ce symbole est une catégorie de visualisation,
        # et non une propriété Schema.org.
        if not properties:
            properties = ["∅"]

        memberships.append(properties)

        percentages.append(
            row["Count"] / total_entities * 100
        )

    upset_data = from_memberships(
        memberships,
        data=percentages
    )

    # Complétude des propriétés Schema.org
    property_completeness = dict(
        zip(
            properties_df["Property"],
            properties_df["Completeness (%)"]
        )
    )

    # Le symbole ∅ ne possède pas de complétude Schema.org.
    property_completeness.pop("∅", None)

    # Création de la figure
    fig = plt.figure(figsize=(18, 11))

    upset = UpSet(
        upset_data,
        subset_size="sum",
        show_counts=False,
        sort_by="cardinality"
    )

    axes = upset.plot(fig=fig)

    # Graphique des intersections : pourcentage d'entités
    ax_intersections = axes["intersections"]
    ax_intersections.set_ylabel(
        "Pourcentage d'entités (%)"
    )

    # Valeur au-dessus de chaque barre
    for bar in ax_intersections.patches:
        height = bar.get_height()
        ax_intersections.annotate(
            f"{height:.1f} %",
            xy=(bar.get_x() + bar.get_width() / 2, height),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            rotation=90,
            fontsize=9
        )

    ax_intersections.margins(y=0.2)

    # Graphique des ensembles : complétude des propriétés
    ax_totals = axes["totals"]

    # Récupération des propriétés affichées par UpSet
    properties = [
        tick.get_text()
        for tick in ax_totals.get_yticklabels()
    ]
    y_positions = ax_totals.get_yticks()

    completeness_values = [
        property_completeness.get(prop, 0)
        for prop in properties
    ]

    # Remplacement des barres par les complétudes
    ax_totals.clear()

    ax_totals.barh(
        y_positions,
        completeness_values
    )

    ax_totals.set_yticks(y_positions)
    ax_totals.set_yticklabels(properties)
    ax_totals.set_xlabel("Complétude (%)")
    ax_totals.set_xlim(0, 100)
    ax_totals.set_ylabel("Propriétés Schema.org")

    # Valeurs sur les barres de complétude
    for y, value in zip(y_positions, completeness_values):
        ax_totals.annotate(
            f"{value:.1f} %",
            xy=(value, y),
            xytext=(4, 0),
            textcoords="offset points",
            va="center"
        )

    # Titre
    fig.suptitle(
        f"Top {min(k, len(csets_df))} C-Sets — {class_name}",
        fontsize=16
    )

    fig.tight_layout(rect=[0, 0, 1, 0.95])

    # Sauvegarde
    output_path = os.path.join(
        results_dir,
        f"upset_top_{k}.png"
    )

    os.makedirs(results_dir, exist_ok=True)

    fig.savefig(
        output_path,
        dpi=300,
        bbox_inches="tight"
    )

    export_dir = os.environ.get("UPSET_EXPORT_DIR")
    if export_dir:
        os.makedirs(export_dir, exist_ok=True)
        fig.savefig(
            os.path.join(export_dir, f"{class_name.lower()}_csets.png"),
            dpi=300,
            bbox_inches="tight"
        )

    plt.close(fig)

    print(f"Classe : {class_name}")
    print(f"Nombre total d'entités : {total_entities:,}")
    print(f"Nombre de C-Sets affichés : {len(top_k)}")
    print(f"Visualisation enregistrée : {output_path}")

def plot_classes(class_names, k):
    for class_name in class_names:
        plot_upset(
            class_name,
            k
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--classes",
        nargs="+",
        required=True
    )

    parser.add_argument(
        "--k",
        type=int,
        default=15
    )

    args = parser.parse_args()

    if len(args.classes) == 1 and args.classes[0].lower() == "all":
        selected_classes = list(CLASSES.keys())
    else:
        selected_classes = args.classes

    plot_classes(
        selected_classes,
        args.k
    )