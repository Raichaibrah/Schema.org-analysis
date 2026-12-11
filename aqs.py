"""Calcule les scores AQS à partir des C-Sets et de la complétude imbriquée."""

import argparse
import ast
import json
import os

import pandas as pd

from config import CLASSES, RESULTS_DIR
from csv_storage import find_csv, require_csv, write_dataframe

def load_nested_completeness():
    path = os.path.join(
        RESULTS_DIR,
        "global",
        "nested_completeness.csv"
    )

    resolved = find_csv(path)
    if resolved is None:
        raise FileNotFoundError(
            f"Complétude imbriquée absente : {path}"
        )

    df = pd.read_csv(resolved)

    if df.empty:
        raise ValueError(
            "Le fichier de complétude imbriquée est vide."
        )

    return df


def find_classified_domain_file(class_name):
    config = CLASSES[class_name]

    candidates = [
        os.path.join(
            config["data_dir"],
            "domain_stats_classified.csv"
        ),
        os.path.join(
            config["data_dir"],
            f"{class_name}_domain_stats_classified.csv"
        )
    ]

    for path in candidates:
        if os.path.exists(path):
            return path

    return None


def parse_properties(value):
    if pd.isna(value):
        return {}

    if isinstance(value, dict):
        return value

    try:
        parsed = ast.literal_eval(str(value))
    except (ValueError, SyntaxError):
        return {}

    if not isinstance(parsed, dict):
        return {}

    return parsed


def load_family_data(class_name):
    path = find_classified_domain_file(class_name)

    if path is None:
        print(
            f"{class_name} : "
            "domain_stats_classified.csv absent"
        )
        return None

    with open(path, "r", encoding="utf-8") as f:
        separator = "\t" if "\t" in f.readline() else ","

    df = pd.read_csv(path, sep=separator)

    required_columns = {
        "Famille",
        "Properties and Density",
        "#Entities of class"
    }

    missing = required_columns - set(df.columns)

    if missing:
        raise ValueError(
            f"{class_name} : colonnes manquantes : "
            f"{', '.join(sorted(missing))}"
        )

    return df


def get_family_properties(df):
    families = {}

    for _, row in df.iterrows():
        family = row["Famille"]

        if pd.isna(family):
            continue

        family = str(family).strip()

        if not family:
            continue

        properties = parse_properties(
            row["Properties and Density"]
        )

        if family not in families:
            families[family] = set()

        families[family].update(
            properties.keys()
        )

    return families


def compute_family_avp(df):
    results = {}

    for family, family_df in df.groupby("Famille"):
        if pd.isna(family):
            continue

        family = str(family).strip()

        total_entities = family_df[
            "#Entities of class"
        ].sum()

        if total_entities == 0:
            results[family] = 0
            continue

        total_property_occurrences = 0

        for _, row in family_df.iterrows():
            properties = parse_properties(
                row["Properties and Density"]
            )

            total_property_occurrences += (
                len(properties)
                * row["#Entities of class"]
            )

        results[family] = (
            total_property_occurrences
            / total_entities
        )

    return results


def get_reference_completeness(class_name, nested_df):
    """{propriété: complétude imbriquée} pour une classe, ou {} si absente."""
    class_nested = nested_df[
        nested_df["Descendant classes considered"].map(
            lambda s: class_name in [c.strip() for c in str(s).split(",")]
        )
    ].copy()

    if class_nested.empty:
        return {}

    # Propriété héritée de plusieurs classes sources : on garde la plus
    # générale (celle qui regroupe le plus d'entités).
    class_nested["Property"] = class_nested["Property"].map(
        lambda uri: uri.rsplit("/", 1)[-1]
    )
    class_nested = (
        class_nested
        .sort_values("Entities", ascending=False)
        .drop_duplicates(subset="Property")
    )

    return dict(zip(class_nested["Property"], class_nested["Proportion"]))


def weighted_median(values, weights):
    order = values.argsort()
    values, weights = values[order], weights[order]
    cumulative = weights.cumsum()
    return float(values[cumulative >= cumulative[-1] / 2][0])


def compute_class_aqs(class_name, nested_df, results_dir=None):
    """
    AQS de la classe entière : score par C-Set (somme des complétudes
    imbriquées de ses propriétés de référence / somme sur toutes les
    propriétés de référence), pondéré par l'effectif du C-Set.
    """
    reference = get_reference_completeness(class_name, nested_df)

    if not reference:
        print(f"{class_name} : aucune propriété de référence")
        return None

    if results_dir is None:
        results_dir = CLASSES[class_name]["results_dir"]
    path = os.path.join(results_dir, "csets.csv")

    resolved = find_csv(path)
    if resolved is None:
        print(f"{class_name} : csets.csv absent")
        return None

    csets = pd.read_csv(resolved)
    counts = pd.to_numeric(csets["Count"], errors="coerce").fillna(0)
    denominator = sum(reference.values())

    if counts.sum() == 0 or denominator == 0:
        return None

    scores = csets["C-Set"].map(
        lambda cset: sum(
            reference.get(prop.strip(), 0)
            for prop in str(cset).split(",")
            if prop.strip()
        ) / denominator
    ).to_numpy(dtype=float)
    weights = counts.to_numpy(dtype=float)

    mode_scores = pd.Series(scores.round(4)).groupby(
        scores.round(4)
    ).apply(lambda s: weights[s.index].sum())

    mean = float((scores * weights).sum() / weights.sum())
    median = weighted_median(scores, weights)
    mode = float(mode_scores.idxmax())

    # Nombre de propriétés du C-Set au score maximal (le plus petit si égalité).
    best = csets.loc[scores == scores.max(), "C-Set"].map(
        lambda cset: len([p for p in str(cset).split(",") if p.strip()])
    )

    return {
        "Class": class_name,
        "Entities": int(weights.sum()),
        "Reference properties": len(reference),
        "Max C-Set properties": int(best.min()),
        "AQS min": float(scores.min()),
        "AQS max": float(scores.max()),
        "AQS mode": mode,
        "AQS mean": mean,
        "AQS median": median,
        "AQS min (%)": float(scores.min()) * 100,
        "AQS max (%)": float(scores.max()) * 100,
        "AQS mode (%)": mode * 100,
        "AQS mean (%)": mean * 100,
        "AQS median (%)": median * 100,
    }


def compute_aqs_for_class(
    class_name,
    nested_df
):
    reference_completeness = get_reference_completeness(
        class_name,
        nested_df
    )

    if not reference_completeness:
        return []

    domain_df = load_family_data(
        class_name
    )

    if domain_df is None:
        return []

    family_properties = get_family_properties(
        domain_df
    )

    family_avp = compute_family_avp(
        domain_df
    )

    reference_properties = set(
        reference_completeness.keys()
    )

    reference_sum = sum(
        reference_completeness.values()
    )

    results = []

    for family, properties in family_properties.items():
        family_reference_properties = (
            properties & reference_properties
        )

        family_sum = sum(
            reference_completeness[prop]
            for prop in family_reference_properties
        )

        coverage = (
            len(family_reference_properties)
            / len(reference_properties)
            if reference_properties
            else 0
        )

        aqs = (
            family_sum / reference_sum
            if reference_sum > 0
            else 0
        )

        results.append({
            "Class": class_name,
            "Famille": family,
            "Reference properties": len(
                reference_properties
            ),
            "Family properties": len(
                properties
            ),
            "Family properties in reference": len(
                family_reference_properties
            ),
            "Coverage_F": coverage,
            "Coverage_F (%)": coverage * 100,
            "AQS_F": aqs,
            "AQS_F (%)": aqs * 100,
            "AvP_F": family_avp.get(
                family,
                0
            )
        })

    return results


def write_latex_aqs(df, output_dir):
    header = (
        r"\textbf{Classe} & "
        r"\makecell{\textbf{AQS}\\\textbf{moyen}} & "
        r"\makecell{\textbf{AQS}\\\textbf{médian}} & "
        r"\makecell{\textbf{AQS}\\\textbf{mode}} & "
        r"\makecell{\textbf{AQS}\\\textbf{min}} & "
        r"\makecell{\textbf{AQS}\\\textbf{max}} & "
        r"\makecell{\textbf{Propriétés}\\\textbf{C-Set max}} & "
        r"\makecell{\textbf{Nombre}\\\textbf{de }$P_T$} \\"
    )

    lines = [
        r"\begin{table}[htbp]",
        r"\centering",
        r"\begin{tabular}{lrrrrrrr}",
        r"\hline",
        header,
        r"\hline",
    ]

    for _, r in df.iterrows():
        lines.append(
            f"{r['Class']} & {r['AQS mean']:.2f} & {r['AQS median']:.2f} & "
            f"{r['AQS mode']:.2f} & {r['AQS min']:.2f} & "
            f"{r['AQS max']:.2f} & {int(r['Max C-Set properties'])} & "
            f"{int(r['Reference properties'])} \\\\"
        )

    lines += [
        r"\hline",
        r"\end{tabular}",
        r"\caption{AQS par classe}",
        r"\label{tab:aqs_by_class}",
        r"\end{table}",
        "",
    ]

    path = os.path.join(output_dir, "aqs_by_class.tex")

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Tableau LaTeX sauvegardé : {path}")


def compute_aqs(
    class_names
):
    nested_df = load_nested_completeness()

    all_results = []
    class_results = []

    for class_name in class_names:
        results = compute_aqs_for_class(
            class_name,
            nested_df
        )

        all_results.extend(results)

        class_aqs = compute_class_aqs(class_name, nested_df)

        if class_aqs is not None:
            class_results.append(class_aqs)

    result_df = pd.DataFrame(
        all_results
    )

    output_dir = os.path.join(
        RESULTS_DIR,
        "global"
    )

    os.makedirs(
        output_dir,
        exist_ok=True
    )

    class_path = os.path.join(output_dir, "aqs_by_class.csv")
    new_class_df = pd.DataFrame(class_results)

    # Conserve les classes déjà calculées lors d'exécutions précédentes.
    previous_path = find_csv(class_path)
    if previous_path is not None and not new_class_df.empty:
        previous = pd.read_csv(previous_path)
        previous = previous[~previous["Class"].isin(new_class_df["Class"])]
        new_class_df = pd.concat([previous, new_class_df], ignore_index=True)

    class_path = write_dataframe(new_class_df, class_path, index=False, encoding="utf-8-sig")
    print(f"AQS par classe sauvegardé : {class_path}")

    write_latex_aqs(new_class_df, output_dir)

    output_path = os.path.join(
        output_dir,
        "aqs.csv"
    )

    output_path = write_dataframe(result_df,
        output_path,
        index=False
    )

    print(
        f"Résultat sauvegardé : {output_path}"
    )

    return result_df


def compute_nested_type_aqs():
    nested_root = os.path.join(RESULTS_DIR, "ALL_NESTED")
    manifest_path = os.path.join(nested_root, "manifest.json")
    completeness_path = os.path.join(
        RESULTS_DIR, "global", "nested_type_completeness.csv"
    )
    if not os.path.isfile(manifest_path):
        raise FileNotFoundError(f"Nested type manifest missing: {manifest_path}")
    if find_csv(completeness_path) is None:
        raise FileNotFoundError(
            f"Nested type completeness missing: {completeness_path}"
        )

    with open(manifest_path, encoding="utf-8") as stream:
        manifest = json.load(stream)
    nested_df = pd.read_csv(require_csv(completeness_path))

    results = []
    for type_name, info in sorted(manifest.get("types", {}).items()):
        if not type_name:
            continue
        type_dir = os.path.join(nested_root, info["directory"])
        result = compute_class_aqs(type_name, nested_df, results_dir=type_dir)
        if result is not None:
            result["Source primary classes"] = ", ".join(
                info.get("primary_classes", [])
            )
            results.append(result)

    output_dir = os.path.join(RESULTS_DIR, "global")
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, "aqs_by_nested_type.csv")
    result_df = pd.DataFrame(results)
    output_path = write_dataframe(result_df, output_path, index=False, encoding="utf-8-sig")
    print(f"AQS for aggregated nested types saved: {output_path}")
    return result_df


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--classes",
        nargs="+",
        required=True
    )
    parser.add_argument(
        "--nested-types",
        action="store_true",
        help="Calcule aussi l'AQS des types imbriqués agrégés.",
    )

    args = parser.parse_args()

    if (
        len(args.classes) == 1
        and args.classes[0].lower() == "all"
    ):
        selected_classes = list(
            CLASSES.keys()
        )
    else:
        selected_classes = args.classes

    compute_aqs(selected_classes)
    if args.nested_types:
        compute_nested_type_aqs()