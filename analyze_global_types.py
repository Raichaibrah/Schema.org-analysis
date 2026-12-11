"""
Analyse les types Schema.org agrégés et produit les rapports de synthèse.
"""

import os
import json
from pathlib import Path
import pandas as pd

from config import RESULTS_DIR
from type_summaries import TypeSummary, TypeSummaryCollection
from csv_storage import require_csv, write_dataframe


def load_aggregated_type_summaries():
    """Load per-type summaries from the aggregated nested-type results."""
    collection = TypeSummaryCollection("WDC_2024-12_Global")
    print("=" * 70)
    print("LOADING TYPE SUMMARIES FROM EXTRACTION")
    print("=" * 70)

    all_types_dir = os.path.join(RESULTS_DIR, "ALL_NESTED")

    manifest_path = os.path.join(all_types_dir, "manifest.json")
    if not os.path.exists(manifest_path):
        print(f"Nested type manifest missing: {manifest_path}")
        return None

    with open(manifest_path, encoding="utf-8") as stream:
        manifest = json.load(stream)
    type_entries = manifest.get("types", {})
    if not type_entries:
        print("No *_global.csv files found")
        return None

    print(f"\nLoading {len(type_entries)} nested types...\n")

    for index, (type_name, info) in enumerate(sorted(type_entries.items()), 1):
        if not type_name:
            continue
        type_dir = Path(all_types_dir) / info["directory"]
        csets_path = type_dir / "csets.csv"
        occurrences_path = type_dir / "property_occurrences.csv"
        csets_df = pd.read_csv(require_csv(csets_path))
        occurrences_df = pd.read_csv(require_csv(occurrences_path))
        entity_count = int(pd.to_numeric(csets_df["Count"], errors="raise").sum())
        properties = set(occurrences_df["Property"].dropna().astype(str))
        property_occurrences = pd.to_numeric(
            occurrences_df["Occurrences"], errors="raise"
        )
        type_summary = TypeSummary(
            type_name=type_name,
            type_uri=f"http://schema.org/{type_name}",
            entity_count=entity_count,
            property_count=len(properties),
            properties=properties,
            source_classes=set(info.get("primary_classes", [])),
        )
        type_summary.entity_property_pairs = int(property_occurrences.sum())
        for _, row in occurrences_df.iterrows():
            prop = str(row["Property"])
            type_summary.property_density[prop] = (
                int(row["Occurrences"]) / entity_count if entity_count else 0
            )
        type_summary.compute_metrics()
        collection.add_type_summary(type_summary)
        print(
            f"  [{index:3}] {type_name:25} {entity_count:10,} entities  "
            f"{type_summary.property_count:3} props"
        )

    collection.compute_weights()
    coherence = collection.compute_coherence()
    print(f"\nGlobal Coherence: {coherence:.4f}")
    return collection


def analyze_collection(collection):
    """Deep analysis of collection"""
    summary = collection.summary()
    df = collection.to_dataframe()

    analysis = {
        "summary": summary,
        "top_entities": df.nlargest(10, "entity_count").to_dict("records"),
        "top_properties": df.nlargest(10, "property_count").to_dict("records"),
        "cross_domain_types": [
            row for row in df.to_dict("records")
            if row["sources"] and len(row["sources"]) > 1
        ]
    }
    return analysis


def generate_report(collection, output_dir=None):
    """Generate analysis reports"""
    if output_dir is None:
        output_dir = os.path.join(RESULTS_DIR, "ANALYSIS")
    os.makedirs(output_dir, exist_ok=True)

    print(f"\n{'='*70}")
    print("GENERATING REPORTS")
    print(f"{'='*70}\n")

    analysis = analyze_collection(collection)

    report_path = os.path.join(output_dir, "analysis_report.json")
    with open(report_path, "w") as f:
        json.dump(analysis, f, indent=2)
    print(f"  Report JSON: {report_path}")

    metrics_path = os.path.join(output_dir, "metrics.csv")
    df = collection.to_dataframe()
    metrics_path = write_dataframe(df, metrics_path, index=False)
    print(f"  Metrics CSV: {metrics_path}")

    summary_path = os.path.join(output_dir, "SUMMARY.txt")
    with open(summary_path, "w") as f:
        f.write(str(collection))
    print(f"  Summary: {summary_path}")

    return output_dir


def main():
    """Complete pipeline"""
    print("\n" + "="*70)
    print("MAIN PIPELINE - COMPLETE ANALYSIS")
    print("="*70 + "\n")

    collection = load_aggregated_type_summaries()
    if collection is None:
        print("\nError loading type summaries")
        return False

    print(f"\n{len(collection.type_summaries)} type summaries loaded")
    print(f"\n{collection}\n")

    output_dir = generate_report(collection)
    print(f"\nReports generated in: {output_dir}\n")
    return True


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
