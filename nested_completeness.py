
"""Calcule la complétude des propriétés selon la hiérarchie des classes Schema.org."""

import argparse
import json
import os
from collections import defaultdict

import pandas as pd

from config import CLASSES, SCHEMA_FILE, RESULTS_DIR, normalize_schema_uri
from csv_storage import find_csv, require_csv, write_dataframe


RDFS_SUBCLASS_KEYS = (
    "http://www.w3.org/2000/01/rdf-schema#subClassOf",
    "https://www.w3.org/2000/01/rdf-schema#subClassOf",
    "rdfs:subClassOf",
)

DOMAIN_INCLUDES_KEYS = (
    "http://schema.org/domainIncludes",
    "https://schema.org/domainIncludes",
    "schema:domainIncludes",
)


def normalize_uri(value):
    """Normalise une URI Schema.org ou RDF."""
    if isinstance(value, dict):
        value = value.get("@id")

    if not isinstance(value, str) or not value.strip():
        return None

    return normalize_schema_uri(value.strip())


def get_values(item, keys):
    """Récupère une valeur JSON-LD, qu'elle soit simple ou multiple."""
    for key in keys:
        if key in item:
            value = item[key]
            return value if isinstance(value, list) else [value]
    return []


def local_name(uri):
    """Extrait le nom local d'une URI."""
    return uri.rstrip("/").rsplit("/", 1)[-1].rsplit("#", 1)[-1]


def load_schema():
    with open(SCHEMA_FILE, "r", encoding="utf-8") as f:
        schema = json.load(f)

    return schema["@graph"]


def load_hierarchy(graph):
    """Construit la hiérarchie enfant -> parents."""
    class_parents = {}

    for item in graph:
        class_uri = normalize_uri(item.get("@id"))
        if not class_uri:
            continue

        parents = []

        for value in get_values(item, RDFS_SUBCLASS_KEYS):
            parent_uri = normalize_uri(value)
            if parent_uri:
                parents.append(parent_uri)

        if parents:
            class_parents[class_uri] = list(set(parents))

    return class_parents


def is_descendant(child_uri, ancestor_uri, class_parents,
                  include_self=True):
    """Vérifie si child_uri est ancestor_uri ou en descend."""
    if include_self and child_uri == ancestor_uri:
        return True

    visited = set()
    stack = [child_uri]

    while stack:
        current = stack.pop()

        if current in visited:
            continue

        visited.add(current)

        for parent in class_parents.get(current, []):
            if parent == ancestor_uri:
                return True

            if parent not in visited:
                stack.append(parent)

    return False


def load_property_sources(graph):
    """
    Retourne :
        {URI_propriété: {URI_classe_source, ...}}

    Une propriété peut avoir plusieurs classes sources.
    """
    property_sources = defaultdict(set)

    for item in graph:
        property_uri = normalize_uri(item.get("@id"))

        if not property_uri:
            continue

        # Les propriétés Schema.org sont identifiées par leur URI.
        # Les classes et propriétés sont distinguées grâce à leur type.
        types = {
            value.get("@id") if isinstance(value, dict) else value
            for value in get_values(item, ("@type",))
        }

        if not types & {
            "rdf:Property",
            "http://www.w3.org/1999/02/22-rdf-syntax-ns#Property",
        }:
            continue

        for domain in get_values(item, DOMAIN_INCLUDES_KEYS):
            source_uri = normalize_uri(domain)

            if source_uri:
                property_sources[property_uri].add(source_uri)

    return property_sources


def load_class_statistics(class_name):
    """
    Charge property_occurrences.csv pour une classe.

    Colonnes attendues :
        Entities
        Property
        Occurrences
    """
    path = os.path.join(
        CLASSES[class_name]["results_dir"],
        "property_occurrences.csv",
    )

    resolved = find_csv(path)
    if resolved is None:
        print(f"[AVERTISSEMENT] {class_name} : fichier absent")
        return None

    df = pd.read_csv(resolved)

    if "Entities" not in df.columns:
        raise ValueError(f"Colonne 'Entities' absente de {path}")

    if not {"Property", "Occurrences"}.issubset(df.columns):
        raise ValueError(
            f"Colonnes 'Property' et/ou 'Occurrences' absentes de {path}"
        )

    entities = (
        int(pd.to_numeric(df["Entities"], errors="coerce").dropna().iloc[0])
        if not pd.to_numeric(df["Entities"], errors="coerce").dropna().empty
        else 0
    )

    df = df.dropna(subset=["Property"]).copy()
    # Les propriétés sont stockées par nom court (ex. "name").
    df["Property"] = df["Property"].astype(str).map(
        lambda p: normalize_uri(p) or normalize_uri(f"schema:{p}")
    )
    df["Occurrences"] = pd.to_numeric(
        df["Occurrences"], errors="coerce"
    ).fillna(0)

    df = df.dropna(subset=["Property"])

    # Agrège les éventuelles lignes répétées pour une même propriété.
    property_occurrences = (
        df.groupby("Property")["Occurrences"].sum().to_dict()
    )

    return {
        "entities": entities,
        "property_occurrences": property_occurrences,
    }


def load_aggregated_nested_statistics():
    nested_root = os.path.join(RESULTS_DIR, "ALL_NESTED")
    manifest_path = os.path.join(nested_root, "manifest.json")
    if not os.path.isfile(manifest_path):
        raise FileNotFoundError(f"Nested type manifest missing: {manifest_path}")

    with open(manifest_path, encoding="utf-8") as stream:
        manifest = json.load(stream)

    statistics = {}
    for type_name, info in manifest.get("types", {}).items():
        if not type_name:
            continue
        type_dir = os.path.join(nested_root, info["directory"])
        csets = pd.read_csv(require_csv(os.path.join(type_dir, "csets.csv")))
        occurrences = pd.read_csv(
            require_csv(os.path.join(type_dir, "property_occurrences.csv"))
        )
        entity_count = int(pd.to_numeric(csets["Count"], errors="raise").sum())
        property_occurrences = {}
        for _, row in occurrences.iterrows():
            property_uri = normalize_uri(
                str(row["Property"])
            ) or normalize_uri(f"schema:{row['Property']}")
            if property_uri:
                property_occurrences[property_uri] = int(row["Occurrences"])
        statistics[type_name] = {
            "entities": entity_count,
            "property_occurrences": property_occurrences,
        }
    return statistics


def compute_nested_completeness(
    class_names,
    include_self=True,
    statistics_overrides=None,
    output_filename="nested_completeness.csv",
    latex_output_filename="top20_nested_completeness.tex",
    latex_caption="Top 20 des propriétés selon leur complétude imbriquée",
    latex_label="tab:top20-nested-completeness",
):
    graph = load_schema()
    class_parents = load_hierarchy(graph)
    property_sources = load_property_sources(graph)

    # Classes demandées et leurs URI.
    class_uris = {
        name: normalize_uri(
            CLASSES[name]["type"]
            if name in CLASSES
            else f"http://schema.org/{name}"
        )
        for name in class_names
    }

    # Charge les statistiques disponibles une seule fois par classe.
    class_stats = {}
    statistics_overrides = statistics_overrides or {}

    for class_name in class_names:
        stats = statistics_overrides.get(class_name)
        if stats is None:
            stats = load_class_statistics(class_name)

        if stats is not None:
            class_stats[class_name] = stats

    # Regroupe les propriétés par classe source.
    source_properties = defaultdict(set)

    for property_uri, source_uris in property_sources.items():
        for source_uri in source_uris:
            source_properties[source_uri].add(property_uri)

    rows = []

    for source_uri, properties in source_properties.items():
        source_name = local_name(source_uri)

        # Classes sélectionnées qui sont égales à la source
        # ou qui en descendent dans la hiérarchie Schema.org.
        descendants = [
            class_name
            for class_name, class_uri in class_uris.items()
            if class_uri and is_descendant(
                class_uri,
                source_uri,
                class_parents,
                include_self=include_self,
            )
            and class_name in class_stats
        ]

        if not descendants:
            continue

        # Dénominateur : somme des effectifs des classes considérées.
        # Les fichiers agrégés ne permettent pas de dédupliquer entre classes.
        total_entities = sum(
            class_stats[name]["entities"]
            for name in descendants
        )

        if total_entities == 0:
            continue

        for property_uri in sorted(properties):
            # Numérateur : somme des occurrences de la propriété
            # dans les classes descendantes considérées.
            occurrences = sum(
                class_stats[name]["property_occurrences"].get(
                    property_uri, 0
                )
                for name in descendants
            )

            proportion = occurrences / total_entities

            rows.append({
                "Source class": source_name,
                "Source class URI": source_uri,
                "Property": property_uri,
                "Descendant classes considered": ", ".join(descendants),
                "Entities": total_entities,
                "Entities with property": int(occurrences),
                "Proportion": proportion,
                "Proportion (%)": proportion * 100,
            })

    columns = [
        "Source class",
        "Source class URI",
        "Property",
        "Descendant classes considered",
        "Entities",
        "Entities with property",
        "Proportion",
        "Proportion (%)",
    ]

    result_df = pd.DataFrame(rows, columns=columns)

    if not result_df.empty:
        result_df = (
            result_df
            .drop_duplicates(subset=["Source class URI", "Property"])
            .sort_values(["Source class", "Property"])
            .reset_index(drop=True)
        )

    output_dir = os.path.join(RESULTS_DIR, "global")
    os.makedirs(output_dir, exist_ok=True)

    output_path = os.path.join(
        output_dir,
        output_filename,
    )

    output_path = write_dataframe(result_df,
        output_path,
        index=False,
        encoding="utf-8-sig",
    )

    print(f"\nRésultat sauvegardé : {output_path}")
    print(f"Nombre de lignes : {len(result_df)}")

    write_latex_top(
        result_df,
        output_dir,
        output_filename=latex_output_filename,
        caption=latex_caption,
        label=latex_label,
    )

    return result_df


def write_latex_top(
    df,
    output_dir,
    n=20,
    output_filename="top20_nested_completeness.tex",
    caption="Top 20 des propriétés selon leur complétude imbriquée",
    label="tab:top20-nested-completeness",
):
    top = df.sort_values("Proportion", ascending=False).head(n)

    lines = [
        r"\begin{table}[H]",
        r"\centering",
        rf"\caption{{{caption}}}",
        rf"\label{{{label}}}",
        r"\small",
        r"\begin{tabular}{p{2.4cm} p{4.2cm} p{2.4cm} r r p{1.5cm}}",
        r"\toprule",
        r"\makecell{\textbf{Classe}\\\textbf{parente}} &",
        r"\makecell{\textbf{Classes descendantes}\\\textbf{considérées}} &",
        r"\makecell{\textbf{Propriété}} &",
        r"\makecell{\textbf{Entités}} &",
        r"\makecell{\textbf{Occurrences}} &",
        r"\makecell{\textbf{Complétude}\\\textbf{(\%)}} \\",
        r"\midrule",
    ]

    def fmt(value):
        return f"{int(value):,}".replace(",", r"\,")

    for _, r in top.iterrows():
        lines.append(
            f"{r['Source class']} & {r['Descendant classes considered']} & "
            f"{local_name(r['Property'])} & {fmt(r['Entities'])} & "
            f"{fmt(r['Entities with property'])} & "
            f"{r['Proportion (%)']:.2f} \\\\"
        )

    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}", ""]

    path = os.path.join(output_dir, output_filename)

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Tableau LaTeX sauvegardé : {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=(
            "Calcule la complétude des propriétés selon "
            "les classes sources et la hiérarchie Schema.org."
        )
    )

    parser.add_argument(
        "--classes",
        nargs="+",
        required=True,
        help="Noms des classes configurées ou 'all'.",
    )

    parser.add_argument(
        "--exclude-self",
        action="store_true",
        help="Exclut la classe source elle-même de ses descendants.",
    )
    parser.add_argument(
        "--nested-types",
        action="store_true",
        help="Calcule aussi la complétude pour les types imbriqués agrégés.",
    )

    args = parser.parse_args()

    if len(args.classes) == 1 and args.classes[0].lower() == "all":
        selected_classes = list(CLASSES.keys())
    else:
        selected_classes = args.classes

        unknown = set(selected_classes) - set(CLASSES.keys())

        if unknown:
            parser.error(
                "Classes inconnues : " + ", ".join(sorted(unknown))
            )

    include_self = not args.exclude_self
    compute_nested_completeness(
        selected_classes,
        include_self=include_self,
    )
    if args.nested_types:
        nested_statistics = load_aggregated_nested_statistics()
        compute_nested_completeness(
            list(nested_statistics),
            include_self=include_self,
            statistics_overrides=nested_statistics,
            output_filename="nested_type_completeness.csv",
            latex_output_filename="top20_nested_type_completeness.tex",
            latex_caption=(
                "Top 20 des propriétés selon leur complétude des types imbriqués"
            ),
            latex_label="tab:top20-nested-type-completeness",
        )
