"""
MAIN PIPELINE : Complete orchestration
"""

import os
import json
from pathlib import Path
import pandas as pd
from datetime import datetime

from config import CLASSES, RESULTS_DIR
from csets import ConceptSetCollection


def load_all_types_from_extraction():
    """Load C-sets from extraction results"""
    collection = ConceptSetCollection("WDC_2024-12_Global")
    primary_classes = set(CLASSES.keys())
    
    print("=" * 70)
    print("LOADING C-SETS FROM EXTRACTION")
    print("=" * 70)
    
    all_types_dir = os.path.join(RESULTS_DIR, "ALL_TYPES")
    
    if not os.path.exists(all_types_dir):
        print(f"ALL_TYPES directory missing: {all_types_dir}")
        return None
    
    csv_files = list(Path(all_types_dir).glob("*_global.csv"))
    if not csv_files:
        print("No *_global.csv files found")
        return None
    
    print(f"\nLoading {len(csv_files)} global types...\n")
    
    for i, csv_file in enumerate(sorted(csv_files), 1):
        type_name = csv_file.stem.replace("_global", "")
        source_class = type_name if type_name in primary_classes else None
        concept = collection.load_from_csv(str(csv_file), type_name, source_class)
        if concept:
            print(f"  [{i:2}] {type_name:25} {concept.entity_count:10,} entities  {concept.property_count:3} props")
    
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
    df.to_csv(metrics_path, index=False)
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
    
    collection = load_all_types_from_extraction()
    if collection is None:
        print("\nError loading C-sets")
        return False
    
    print(f"\n{len(collection.concepts)} C-sets loaded")
    print(f"\n{collection}\n")
    
    output_dir = generate_report(collection)
    print(f"\nReports generated in: {output_dir}\n")
    return True


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
