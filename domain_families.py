import argparse
import ast
import os
import sqlite3

import pandas as pd

from config import CLASSES, RESULTS_DIR
from extraction import get_state_db_path
from metrics import compute_coverage


def load_top_k_properties(class_name, k):
    """Top-k global de la classe (identique pour toutes les familles)."""
    path = os.path.join(
        CLASSES[class_name]["results_dir"],
        f"top_{k}_csets.csv"
    )

    if not os.path.exists(path):
        raise FileNotFoundError(f"Top-k C-Sets absent : {path}")

    df = pd.read_csv(path)

    properties = set()

    for cset in df["C-Set"]:
        if pd.isna(cset):
            continue

        for prop in str(cset).split(","):
            prop = prop.strip()
            if prop:
                properties.add(prop)

    return properties


def load_nested_completeness():
    path = os.path.join(
        RESULTS_DIR,
        "global",
        "nested_completeness.csv"
    )

    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Complétude imbriquée absente : {path}"
        )

    df = pd.read_csv(path)

    if df.empty:
        raise ValueError("Le fichier de complétude imbriquée est vide.")

    return df


def find_classified_domain_file(class_name):
    config = CLASSES[class_name]

    candidates = [
        os.path.join(
            config["results_dir"],
            "domain_stats_classified.csv"
        ),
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


def normalize_domain(domain):
    domain = str(domain).strip().lower()
    return domain[4:] if domain.startswith("www.") else domain


def load_domain_families(class_name):
    """Table (domain, famille), domaines normalisés comme dans la base."""
    path = find_classified_domain_file(class_name)

    if path is None:
        raise FileNotFoundError(
            f"domain_stats_classified.csv absent pour {class_name}"
        )

    print(f"CSV chargé : {path}")

    # Le fichier peut être séparé par tabulations ou par virgules
    with open(path, "r", encoding="utf-8") as f:
        separator = "\t" if "\t" in f.readline() else ","

    df = pd.read_csv(path, sep=separator)

    missing = {"Domain", "Famille"} - set(df.columns)

    if missing:
        raise ValueError(
            f"{class_name} : colonnes manquantes : "
            f"{', '.join(sorted(missing))}"
        )

    df = df.dropna(subset=["Domain", "Famille"]).copy()
    df["domain"] = df["Domain"].map(normalize_domain)
    df["famille"] = df["Famille"].astype(str).str.strip()
    df = df[df["famille"] != ""]

    return df[["domain", "famille"]].drop_duplicates("domain")


def open_extraction_db(class_name):
    """Ouvre la base des deux passes, qui doivent être terminées."""
    path = get_state_db_path(class_name)

    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Base d'extraction absente : {path} "
            f"(lancer l'extraction de {class_name})"
        )

    conn = sqlite3.connect(path)

    done = {
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT pass FROM progress"
        )
    }

    if not {1, 2} <= done:
        conn.close()
        raise RuntimeError(
            f"{class_name} : extraction incomplète (passes terminées : "
            f"{sorted(done) or 'aucune'}). Relancer l'extraction "
            "pour la reprendre."
        )

    return conn


def compute_family_raw_data(conn, families_df, reference_properties):
    """
    À partir des données brutes (sujets et couples entité-propriété) :
      - nombre d'entités par famille
      - nombre de couples (entité, propriété) par famille
      - occurrences de chaque propriété par famille
      - propriétés de référence présentes pour chaque entité
    """
    # Les domaines de la base peuvent être des sous-domaines
    # (immobilier.edeis.com) de ceux du fichier de classification
    # (edeis.com) : on remonte les suffixes jusqu'à trouver une famille.
    family_by_domain = dict(
        zip(families_df["domain"], families_df["famille"])
    )

    mapping = []
    for (domain,) in conn.execute("SELECT DISTINCT domain FROM subject"):
        labels = normalize_domain(domain).split(".")
        for i in range(len(labels) - 1):
            family = family_by_domain.get(".".join(labels[i:]))
            if family is not None:
                mapping.append((domain, family))
                break

    conn.execute("DROP TABLE IF EXISTS temp.domain_family")
    conn.execute("""
        CREATE TEMP TABLE domain_family (
            domain TEXT PRIMARY KEY,
            famille TEXT NOT NULL
        )
    """)
    conn.executemany(
        "INSERT INTO temp.domain_family VALUES (?, ?)",
        mapping
    )

    entities = pd.read_sql_query("""
        SELECT f.famille AS famille, COUNT(*) AS entities
        FROM subject s
        JOIN temp.domain_family f ON f.domain = s.domain
        GROUP BY f.famille
    """, conn).set_index("famille")["entities"]

    pairs = pd.read_sql_query("""
        SELECT f.famille AS famille, COUNT(*) AS pairs
        FROM entity_property ep
        JOIN subject s ON s.subject = ep.subject
        JOIN temp.domain_family f ON f.domain = s.domain
        GROUP BY f.famille
    """, conn).set_index("famille")["pairs"]

    occurrences = pd.read_sql_query("""
        SELECT f.famille AS famille,
               ep.property AS property,
               COUNT(*) AS occurrences
        FROM entity_property ep
        JOIN subject s ON s.subject = ep.subject
        JOIN temp.domain_family f ON f.domain = s.domain
        GROUP BY f.famille, ep.property
    """, conn)

    reference_df = pd.DataFrame({"property": sorted(reference_properties)})
    reference_df.to_sql("reference_tmp", conn, if_exists="replace", index=False)

    entity_reference = pd.read_sql_query("""
        SELECT s.subject AS subject,
               f.famille AS famille,
               ep.property AS property
        FROM entity_property ep
        JOIN reference_tmp t ON t.property = ep.property
        JOIN subject s ON s.subject = ep.subject
        JOIN temp.domain_family f ON f.domain = s.domain
    """, conn)

    conn.execute("DROP TABLE IF EXISTS reference_tmp")
    conn.commit()

    return entities, pairs, occurrences, entity_reference


def compute_entity_aqs_scores(
    entity_reference,
    family_entities,
    class_nested
):
    """
    Score AQS par entité = somme de la complétude imbriquée des
    propriétés de référence présentes chez l'entité / somme sur toutes
    les propriétés de référence de la classe.
    Les entités sans propriété de référence ont un score de 0.
    """
    weights = class_nested.set_index(
        "Property"
    )["Nested completeness"].to_dict()

    denominator = sum(weights.values())

    scores = {}

    for family, count in family_entities.items():
        family_rows = entity_reference[entity_reference["famille"] == family]

        if denominator > 0 and not family_rows.empty:
            per_entity = (
                family_rows["property"].map(weights).fillna(0)
                .groupby(family_rows["subject"]).sum()
                / denominator
            )
        else:
            per_entity = pd.Series(dtype=float)

        missing = int(count) - len(per_entity)
        values = list(per_entity.values) + [0.0] * max(missing, 0)

        scores[family] = pd.Series(values, dtype=float)

    return scores


def summarize_scores(series):
    if series.empty:
        return 0, 0, 0, 0, 0

    rounded = series.round(4)
    mode = rounded.mode().min()

    return (
        float(series.min()),
        float(series.max()),
        float(mode),
        float(series.mean()),
        float(series.median())
    )


def compute_family_domain_stats(class_name):
    """Nombre de domaines et de C-Sets distincts par famille (fichier WDC)."""
    path = find_classified_domain_file(class_name)

    with open(path, "r", encoding="utf-8") as f:
        separator = "\t" if "\t" in f.readline() else ","

    df = pd.read_csv(path, sep=separator).dropna(
        subset=["Domain", "Famille", "Properties and Density"]
    )

    def to_cset(value):
        try:
            return frozenset(ast.literal_eval(str(value)).keys())
        except (ValueError, SyntaxError):
            return frozenset()

    df["cset"] = df["Properties and Density"].map(to_cset)
    df["famille"] = df["Famille"].astype(str).str.strip()

    grouped = df.groupby("famille")

    return pd.DataFrame({
        "Domains": grouped["Domain"].nunique(),
        "C-Sets": grouped["cset"].nunique()
    })


def analyse_class(class_name, k, nested_df):
    print("=" * 70)
    print(f"ANALYSE PAR FAMILLE : {class_name}")

    families_df = load_domain_families(class_name)
    domain_stats = compute_family_domain_stats(class_name)
    top_k_properties = load_top_k_properties(class_name, k)

    # Lignes dont la classe source est la classe ou un de ses ancêtres
    # (la classe figure dans les descendantes considérées).
    class_nested = nested_df[
        nested_df["Descendant classes considered"].map(
            lambda s: class_name in [c.strip() for c in str(s).split(",")]
        )
    ].copy()

    # Propriété héritée de plusieurs classes sources : on garde la plus
    # générale (celle qui regroupe le plus d'entités).
    class_nested["Property"] = class_nested["Property"].map(
        lambda uri: uri.rsplit("/", 1)[-1]
    )
    class_nested["Nested completeness"] = class_nested["Proportion"]
    class_nested = (
        class_nested
        .sort_values("Entities", ascending=False)
        .drop_duplicates(subset="Property")
    )

    nested_values = class_nested.set_index(
        "Property"
    )["Nested completeness"]

    conn = open_extraction_db(class_name)

    try:
        entities, pairs, occurrences, entity_reference = (
            compute_family_raw_data(
                conn,
                families_df,
                set(nested_values.index)
            )
        )
    finally:
        conn.close()

    scores = compute_entity_aqs_scores(
        entity_reference,
        entities,
        class_nested
    )

    metrics_rows = []
    detail_rows = []

    for family, family_entities in entities.items():
        family_entities = int(family_entities)

        family_occurrences = occurrences[
            occurrences["famille"] == family
        ]

        occurrences_df = family_occurrences.rename(columns={
            "property": "Property",
            "occurrences": "Occurrences"
        })[["Property", "Occurrences"]]

        coverage = compute_coverage(
            top_k_properties,
            occurrences_df,
            family_entities
        )

        avp = (
            int(pairs.get(family, 0)) / family_entities
            if family_entities > 0
            else 0
        )

        aqs_min, aqs_max, aqs_mode, aqs_mean, aqs_median = (
            summarize_scores(scores[family])
        )

        family_props = set(family_occurrences["property"])

        metrics_rows.append({
            "Class": class_name,
            "Famille": family,
            "Entities": family_entities,
            "Domains": int(domain_stats["Domains"].get(family, 0)),
            "C-Sets": int(domain_stats["C-Sets"].get(family, 0)),
            "Properties": len(family_props),
            "Top-k properties": len(family_props & top_k_properties),
            "AvP_F": avp,
            "Coverage_F": coverage,
            "Coverage_F (%)": coverage * 100,
            "AQS_F min": aqs_min,
            "AQS_F max": aqs_max,
            "AQS_F mode": aqs_mode,
            "AQS_F mean": aqs_mean,
            "AQS_F median": aqs_median,
            "AQS_F min (%)": aqs_min * 100,
            "AQS_F max (%)": aqs_max * 100,
            "AQS_F mode (%)": aqs_mode * 100,
            "AQS_F mean (%)": aqs_mean * 100,
            "AQS_F median (%)": aqs_median * 100
        })

        occurrence_values = occurrences_df.set_index(
            "Property"
        )["Occurrences"]

        for prop in sorted(top_k_properties):
            count = int(occurrence_values.get(prop, 0))
            completeness = (
                count / family_entities if family_entities > 0 else 0
            )
            nested = nested_values.get(prop, None)

            detail_rows.append({
                "Class": class_name,
                "Famille": family,
                "Property": prop,
                "Occurrences": count,
                "Completeness": completeness,
                "Completeness (%)": completeness * 100,
                "Nested completeness": nested,
                "Nested completeness (%)": (
                    nested * 100 if nested is not None else None
                )
            })

    metrics_df = pd.DataFrame(metrics_rows)
    details_df = pd.DataFrame(detail_rows)

    results_dir = CLASSES[class_name]["results_dir"]

    metrics_path = os.path.join(
        results_dir,
        f"family_metrics_top_{k}.csv"
    )

    details_path = os.path.join(
        results_dir,
        f"family_property_details_top_{k}.csv"
    )

    if not metrics_df.empty:
        metrics_df = metrics_df.sort_values(
            "Coverage_F",
            ascending=False
        )

        details_df = details_df.sort_values(
            ["Famille", "Completeness"],
            ascending=[True, False]
        )

    metrics_df.to_csv(metrics_path, index=False)
    details_df.to_csv(details_path, index=False)

    print(f"Familles : {len(metrics_df)}")
    print(f"Top-k propriétés : {len(top_k_properties)}")
    print(f"Résultats : {metrics_path}")
    print(f"Détails : {details_path}")

    return metrics_df, details_df


def analyse_classes(class_names, k):
    nested_df = load_nested_completeness()

    all_metrics = []
    all_details = []

    for class_name in class_names:
        metrics_df, details_df = analyse_class(
            class_name,
            k,
            nested_df
        )

        all_metrics.append(metrics_df)
        all_details.append(details_df)

    os.makedirs(os.path.join(RESULTS_DIR, "global"), exist_ok=True)

    if all_metrics:
        global_metrics_path = os.path.join(
            RESULTS_DIR,
            "global",
            f"family_metrics_top_{k}.csv"
        )

        pd.concat(all_metrics, ignore_index=True).to_csv(
            global_metrics_path,
            index=False
        )

        print(f"\nRésultats globaux : {global_metrics_path}")

    if all_details:
        global_details_path = os.path.join(
            RESULTS_DIR,
            "global",
            f"family_property_details_top_{k}.csv"
        )

        pd.concat(all_details, ignore_index=True).to_csv(
            global_details_path,
            index=False
        )

        print(f"Détails globaux : {global_details_path}")

    write_latex_families(k)


def latex_escape(text):
    return (
        str(text)
        .replace("\\", r"\textbackslash{}")
        .replace("&", r"\&")
        .replace("%", r"\%")
        .replace("_", r"\_")
        .replace("#", r"\#")
    )


def format_int(value):
    return f"{int(value):,}".replace(",", r"\,")


def write_latex_families(k):
    """Un tableau LaTeX par classe, à partir des CSV par famille."""
    blocks = []

    for class_name, config in CLASSES.items():
        path = os.path.join(
            config["results_dir"],
            f"family_metrics_top_{k}.csv"
        )

        if not os.path.exists(path):
            continue

        df = pd.read_csv(path)

        if df.empty:
            continue

        df = df.sort_values("Coverage_F", ascending=False)

        rows = []
        for _, r in df.iterrows():
            rows.append(
                f"{latex_escape(r['Famille'])} & "
                f"{format_int(r['Domains'])} & "
                f"{format_int(r['C-Sets'])} & "
                f"{format_int(r['Entities'])} & "
                f"{int(r['Properties'])} & "
                f"{r['AvP_F']:.2f} & "
                f"{r['Coverage_F (%)']:.2f} & "
                f"{r['AQS_F mean']:.4f} & "
                f"{r['AQS_F median']:.4f} \\\\"
            )

        label = class_name.lower()
        blocks.append("\n".join([
            r"\begin{table}[H]",
            r"\centering",
            r"\caption{Statistiques des familles de domaines pour la classe "
            rf"\textit{{{class_name}}}}}",
            rf"\label{{tab:{label}-family-stats}}",
            r"\footnotesize",
            r"\begin{tabular}{p{4.2cm} r r r r r r r r}",
            r"\toprule",
            r"\textbf{Famille} &",
            r"\makecell{\textbf{Nb.}\\\textbf{domaines}} &",
            r"\makecell{\textbf{Nb.}\\\textbf{C-Sets}} &",
            r"\textbf{Entités} &",
            r"\makecell{\textbf{Nb.}\\\textbf{prop.}} &",
            r"\textbf{AvP} &",
            r"\makecell{\textbf{Coverage}\\\textbf{(\%)}} &",
            r"\makecell{\textbf{AQS}\\\textbf{moyen}} &",
            r"\makecell{\textbf{AQS}\\\textbf{médian}} \\",
            r"\midrule",
            *rows,
            r"\bottomrule",
            r"\end{tabular}",
            r"\end{table}",
        ]))

    output_path = os.path.join(
        RESULTS_DIR,
        "global",
        f"family_metrics_top_{k}.tex"
    )

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n\n".join(blocks) + "\n")

    print(f"LaTeX familles : {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Analyse des familles de domaines"
    )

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

    if (
        len(args.classes) == 1
        and args.classes[0].lower() == "all"
    ):
        selected_classes = list(CLASSES.keys())
    else:
        unknown = [
            class_name
            for class_name in args.classes
            if class_name not in CLASSES
        ]

        if unknown:
            raise ValueError(
                f"Classes inconnues : {', '.join(unknown)}"
            )

        selected_classes = args.classes

    analyse_classes(
        selected_classes,
        args.k
    )


if __name__ == "__main__":
    main()
