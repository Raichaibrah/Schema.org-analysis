
"""Calcule l'AvP et la coverage des classes et des types imbriqués agrégés."""

import argparse
import json
import os

import pandas as pd

from config import CLASSES, RESULTS_DIR
from csv_storage import find_csv, require_csv, write_dataframe


def validate_class(class_name):
    if class_name not in CLASSES:
        raise ValueError(
            f"Classe inconnue : {class_name}. "
            f"Classes disponibles : {list(CLASSES.keys())}"
        )


def load_csets(class_name):
    validate_class(class_name)

    path = os.path.join(
        CLASSES[class_name]["results_dir"],
        "csets.csv"
    )

    resolved = find_csv(path)
    if resolved is None:
        raise FileNotFoundError(
            f"C-Sets absents pour {class_name} : {path}"
        )

    df = pd.read_csv(resolved)

    if df.empty:
        raise ValueError(
            f"Aucun C-Set disponible pour {class_name}"
        )

    required_columns = {"C-Set", "Count"}
    missing = required_columns - set(df.columns)

    if missing:
        raise ValueError(
            f"Colonnes manquantes dans {path} : {missing}"
        )

    df["Count"] = pd.to_numeric(
        df["Count"], errors="raise"
    )

    if (df["Count"] < 0).any():
        raise ValueError(
            f"Les comptes des C-Sets ne peuvent pas être négatifs."
        )

    # Les C-Sets les plus fréquents apparaissent en premier.
    return df.sort_values(
        "Count", ascending=False
    ).reset_index(drop=True)


def load_property_occurrences(class_name):
    validate_class(class_name)

    path = os.path.join(
        CLASSES[class_name]["results_dir"],
        "property_occurrences.csv"
    )

    resolved = find_csv(path)
    if resolved is None:
        raise FileNotFoundError(
            f"Occurrences absentes pour {class_name} : {path}"
        )

    df = pd.read_csv(resolved)

    required_columns = {"Property", "Occurrences"}
    missing = required_columns - set(df.columns)

    if missing:
        raise ValueError(
            f"Colonnes manquantes dans {path} : {missing}"
        )

    df["Occurrences"] = pd.to_numeric(
        df["Occurrences"], errors="raise"
    )

    return df


def extract_properties(cset):
    """
    Convertit la chaîne d'un C-Set en ensemble de propriétés.
    Une valeur vide ou NaN correspond à un C-Set vide.
    """
    if pd.isna(cset) or not str(cset).strip():
        return set()

    return {
        prop.strip()
        for prop in str(cset).split(",")
        if prop.strip()
    }


def compute_avp(csets_df, total_entities):
    """
    AvP = nombre moyen de propriétés par entité,
    en tenant compte de tous les C-Sets, y compris le C-Set vide.
    """
    if total_entities <= 0:
        return 0.0

    total_property_occurrences = 0

    for _, row in csets_df.iterrows():
        properties = extract_properties(row["C-Set"])

        total_property_occurrences += (
            len(properties) * int(row["Count"])
        )

    return total_property_occurrences / total_entities


def get_top_k(csets_df, k):
    if not isinstance(k, int) or k <= 0:
        raise ValueError("k doit être un entier strictement positif.")

    # Le C-Set vide reste éligible au classement.
    # Il est classé selon son nombre d'occurrences,
    # comme les autres C-Sets.
    return csets_df.head(k).copy()


def get_top_k_properties(top_k_df):
    """
    Renvoie les propriétés distinctes présentes dans les C-Sets
    du Top-k. Le C-Set vide n'ajoute aucune propriété.
    """
    properties = set()

    for cset in top_k_df["C-Set"]:
        properties.update(extract_properties(cset))

    return properties


def compute_coverage(
    top_k_properties,
    property_occurrences_df,
    total_entities
):
    """
    Coverage = somme des occurrences des propriétés distinctes
    du Top-k / (nombre de propriétés distinctes * nombre d'entités).

    Les occurrences sont celles calculées sur l'ensemble des entités.
    """
    if not top_k_properties or total_entities <= 0:
        return 0.0

    occurrences = (
        property_occurrences_df
        .groupby("Property")["Occurrences"]
        .sum()
    )

    covered_occurrences = sum(
        occurrences.get(prop, 0)
        for prop in top_k_properties
    )

    denominator = len(top_k_properties) * total_entities

    return covered_occurrences / denominator


def compute_metrics(class_name, k):
    csets_df = load_csets(class_name)
    properties_df = load_property_occurrences(class_name)
    return compute_metrics_from_frames(
        class_name,
        csets_df,
        properties_df,
        CLASSES[class_name]["results_dir"],
        k,
    )


def compute_metrics_from_frames(class_name, csets_df, properties_df, results_dir, k):
    total_entities = int(csets_df["Count"].sum())

    if total_entities <= 0:
        raise ValueError(
            f"Le nombre total d'entités est nul pour {class_name}."
        )

    top_k_df = get_top_k(csets_df, k)
    top_k_properties = get_top_k_properties(top_k_df)

    avp = compute_avp(
        csets_df,
        total_entities
    )

    coverage = compute_coverage(
        top_k_properties,
        properties_df,
        total_entities
    )

    os.makedirs(results_dir, exist_ok=True)

    top_k_path = os.path.join(
        results_dir,
        f"top_{k}_csets.csv"
    )

    top_k_path = write_dataframe(top_k_df,
        top_k_path,
        index=False
    )

    metrics = pd.DataFrame([{
        "Class": class_name,
        "Entities": total_entities,
        "Top-k": k,
        "Top-k C-Sets": len(top_k_df),
        "Top-k properties": len(top_k_properties),
        "AvP": avp,
        "Coverage": coverage,
        "Coverage (%)": coverage * 100
    }])

    metrics_path = os.path.join(
        results_dir,
        f"metrics_top_{k}.csv"
    )

    metrics_path = write_dataframe(metrics,
        metrics_path,
        index=False
    )

    print("=" * 70)
    print(f"ANALYSE : {class_name}")
    print(f"Entités : {total_entities:,}")
    print(f"Top-k demandé : {k}")
    print(f"C-Sets analysés : {len(top_k_df)}")
    print(f"Propriétés distinctes du Top-k : {len(top_k_properties)}")
    print(f"AvP : {avp:.4f}")
    print(f"Coverage : {coverage:.4f}")
    print(f"Coverage (%) : {coverage * 100:.2f}")
    print(f"Top-k sauvegardé : {top_k_path}")
    print(f"Métriques sauvegardées : {metrics_path}")

    return metrics


def compute_nested_type_metrics(k):
    nested_root = os.path.join(RESULTS_DIR, "ALL_NESTED")
    manifest_path = os.path.join(nested_root, "manifest.json")
    if not os.path.isfile(manifest_path):
        raise FileNotFoundError(f"Nested type manifest missing: {manifest_path}")

    with open(manifest_path, encoding="utf-8") as stream:
        manifest = json.load(stream)

    results = []
    for type_name, info in sorted(manifest.get("types", {}).items()):
        if not type_name:
            continue
        type_dir = os.path.join(nested_root, info["directory"])
        csets_df = pd.read_csv(require_csv(os.path.join(type_dir, "csets.csv")))
        properties_df = pd.read_csv(
            require_csv(os.path.join(type_dir, "property_occurrences.csv"))
        )
        metrics = compute_metrics_from_frames(
            type_name, csets_df, properties_df, type_dir, k
        )
        row = metrics.iloc[0].to_dict()
        row["Source primary classes"] = ", ".join(info.get("primary_classes", []))
        results.append(row)

    summary = pd.DataFrame(results)
    output_dir = os.path.join(RESULTS_DIR, "global")
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, f"metrics_nested_types_top_{k}.csv")
    output_path = write_dataframe(summary, output_path, index=False, encoding="utf-8-sig")
    print(f"Nested type metrics saved: {output_path}")
    return summary


def write_global_metrics(k):
    """Récapitulatif de toutes les classes ayant un metrics_top_k.csv."""
    frames = []

    for class_name, config in CLASSES.items():
        path = os.path.join(config["results_dir"], f"metrics_top_{k}.csv")

        resolved = find_csv(path)
        if resolved is not None:
            frames.append(pd.read_csv(resolved))

    if not frames:
        return None

    summary = pd.concat(frames, ignore_index=True)

    output_dir = os.path.join(RESULTS_DIR, "global")
    os.makedirs(output_dir, exist_ok=True)

    output_path = os.path.join(output_dir, f"metrics_top_{k}.csv")
    output_path = write_dataframe(summary, output_path, index=False, encoding="utf-8-sig")

    print(f"Récapitulatif global sauvegardé : {output_path}")

    write_latex_metrics(summary, k, output_dir)

    return summary


def write_latex_metrics(summary, k, output_dir):
    lines = [
        r"\begin{table}[htbp]",
        r"\centering",
        r"\begin{tabular}{lrrrrr}",
        r"\hline",
        rf"Classe & Entités & Propriétés top-{k} & AvP & Coverage "
        r"& Coverage (\%) \\",
        r"\hline",
    ]

    for _, row in summary.iterrows():
        entities = f"{int(row['Entities']):,}".replace(",", r"\,")
        lines.append(
            f"{row['Class']} & {entities} & "
            f"{int(row['Top-k properties'])} & {row['AvP']:.2f} & "
            f"{row['Coverage']:.3f} & {row['Coverage (%)']:.1f} \\\\"
        )

    lines += [
        r"\hline",
        r"\end{tabular}",
        rf"\caption{{Métriques par classe (top-{k} C-Sets)}}",
        r"\label{tab:metrics_top" + str(k) + "}",
        r"\end{table}",
        "",
    ]

    path = os.path.join(output_dir, f"metrics_top_{k}.tex")

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Tableau LaTeX sauvegardé : {path}")


def compute_metrics_classes(class_names, k):
    results = []

    for class_name in class_names:
        results.append(
            compute_metrics(class_name, k)
        )

    return pd.concat(
        results,
        ignore_index=True
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Calcul des métriques AvP et Coverage par classe."
    )

    parser.add_argument(
        "--classes",
        nargs="+",
        required=True,
        help="Noms des classes à analyser, ou 'all'."
    )

    parser.add_argument(
        "--k",
        type=int,
        default=15,
        help="Nombre de C-Sets les plus fréquents à analyser."
    )
    parser.add_argument(
        "--nested-types",
        action="store_true",
        help="Calcule aussi AvP et coverage pour les types imbriqués agrégés.",
    )

    args = parser.parse_args()

    if args.k <= 0:
        parser.error("--k doit être strictement positif.")

    if len(args.classes) == 1 and args.classes[0].lower() == "all":
        selected_classes = list(CLASSES.keys())
    else:
        selected_classes = args.classes

    unknown_classes = [
        name for name in selected_classes
        if name not in CLASSES
    ]

    if unknown_classes:
        parser.error(
            f"Classes inconnues : {unknown_classes}. "
            f"Classes disponibles : {list(CLASSES.keys())}"
        )

    results_df = compute_metrics_classes(
        selected_classes,
        args.k
    )

    write_global_metrics(args.k)
    if args.nested_types:
        compute_nested_type_metrics(args.k)

    print("\nRÉCAPITULATIF")
    print(results_df.to_string(index=False))
