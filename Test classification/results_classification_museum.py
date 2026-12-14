import argparse
from pathlib import Path

import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Évalue plusieurs classifications par rapport à une référence."
    )
    parser.add_argument(
        "--input", required=True, type=Path,
        help="CSV à évaluer."
    )
    parser.add_argument(
        "--output-dir", type=Path,
        help="Dossier de sortie (défaut : dossier du fichier d'entrée)."
    )
    parser.add_argument("--separator", default=";")
    parser.add_argument("--encoding", default="cp1252")
    parser.add_argument("--reference-column", default="Famille")
    parser.add_argument("--gemini-column", default="Classification de gemini")
    parser.add_argument("--meta-column", default="Classification de meta")
    parser.add_argument("--claude-column", default="Classification de Claude")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    input_file = args.input.expanduser().resolve()
    output_dir = args.output_dir or input_file.parent
    output_dir = output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(
        input_file,
        sep=args.separator,
        encoding=args.encoding
    )
    df.columns = df.columns.str.strip()

    print("Colonnes détectées :", df.columns.tolist())
    print("Dimensions :", df.shape)

    reference = args.reference_column
    models = {
        "Gemini": args.gemini_column,
        "Meta": args.meta_column,
        "Claude": args.claude_column
    }
    required_columns = [reference] + list(models.values())
    missing_columns = [
        column for column in required_columns if column not in df.columns
    ]
    if missing_columns:
        raise ValueError(
            f"Colonnes introuvables : {missing_columns}\n"
            f"Colonnes disponibles : {df.columns.tolist()}"
        )

    valid_all = df[required_columns].dropna().copy()
    for column in required_columns:
        valid_all[column] = valid_all[column].astype(str).str.strip()
        valid_all = valid_all[valid_all[column] != ""]
    valid_all = valid_all.reset_index(drop=True)

    if valid_all.empty:
        raise ValueError(
            "Aucune ligne complète ne contient la référence et les trois prédictions."
        )

    print("\nNombre de lignes évaluées :", len(valid_all))
    metrics = []

    for model, prediction_column in models.items():
        y_true = valid_all[reference]
        y_pred = valid_all[prediction_column]
        labels = sorted(set(y_true) | set(y_pred))

        accuracy = accuracy_score(y_true, y_pred)
        precision_macro = precision_score(
            y_true, y_pred, labels=labels, average="macro", zero_division=0
        )
        recall_macro = recall_score(
            y_true, y_pred, labels=labels, average="macro", zero_division=0
        )
        f1_macro = f1_score(
            y_true, y_pred, labels=labels, average="macro", zero_division=0
        )
        f1_weighted = f1_score(
            y_true, y_pred, labels=labels, average="weighted", zero_division=0
        )

        metrics.append({
            "Modèle": model,
            "Nombre de domaines": len(valid_all),
            "Accuracy": accuracy,
            "Précision macro": precision_macro,
            "Rappel macro": recall_macro,
            "F1 macro": f1_macro,
            "F1 pondéré": f1_weighted
        })

        print(f"\n{'=' * 60}")
        print(f"RAPPORT DE CLASSIFICATION : {model}")
        print(f"{'=' * 60}")
        print(classification_report(
            y_true, y_pred, labels=labels, zero_division=0
        ))

        matrix = confusion_matrix(y_true, y_pred, labels=labels)
        confusion_df = pd.DataFrame(matrix, index=labels, columns=labels)
        confusion_df.to_csv(
            output_dir / f"confusion_matrix_{model.lower()}.csv",
            sep=";",
            encoding="utf-8-sig"
        )

    metrics_df = pd.DataFrame(metrics)
    print("\nCOMPARAISON DES MÉTRIQUES")
    print(metrics_df.round(4).to_string(index=False))
    metrics_df.to_csv(
        output_dir / "classification_metrics.csv",
        index=False,
        sep=";",
        encoding="utf-8-sig"
    )

    print("\nCONFORMITÉ AVEC LA RÉFÉRENCE")
    for model, prediction_column in models.items():
        y_true = valid_all[reference]
        y_pred = valid_all[prediction_column]
        conforms = int((y_true == y_pred).sum())
        rate = accuracy_score(y_true, y_pred)
        print(f"{model}: {rate:.2%} ({conforms}/{len(valid_all)})")

        df[f"Conformité {model}"] = (
            df[reference].astype("string").str.strip()
            == df[prediction_column].astype("string").str.strip()
        )

    print("\nACCORD ENTRE LES MODÈLES")
    comparisons = {
        "Gemini=Claude": (args.gemini_column, args.claude_column),
        "Gemini=Meta": (args.gemini_column, args.meta_column),
        "Meta=Claude": (args.meta_column, args.claude_column)
    }

    for comparison, (column1, column2) in comparisons.items():
        prediction1 = valid_all[column1]
        prediction2 = valid_all[column2]
        agreements = int((prediction1 == prediction2).sum())
        rate = (prediction1 == prediction2).mean()
        print(f"{comparison}: {rate:.2%} ({agreements}/{len(valid_all)})")

        df[comparison] = (
            df[column1].astype("string").str.strip()
            == df[column2].astype("string").str.strip()
        )

    corrected_file = (
        output_dir / f"{input_file.stem}_corrige.csv"
    )
    df.to_csv(
        corrected_file,
        index=False,
        sep=";",
        encoding="utf-8-sig"
    )

    print("\nRésultats exportés dans :", output_dir)
    print("- classification_metrics.csv")
    print(f"- {corrected_file.name}")
    print("- confusion_matrix_gemini.csv")
    print("- confusion_matrix_meta.csv")
    print("- confusion_matrix_claude.csv")
    print("\nÉvaluation terminée.")


if __name__ == "__main__":
    main()
