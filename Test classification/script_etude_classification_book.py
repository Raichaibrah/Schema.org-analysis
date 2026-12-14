import argparse
from pathlib import Path

import pandas as pd


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Compare deux colonnes de classification dans un fichier CSV."
    )
    parser.add_argument(
        "--input", required=True, type=Path,
        help="CSV à analyser."
    )
    parser.add_argument(
        "--output-dir", type=Path,
        help="Dossier de sortie (défaut : « Resultats analyse Book » près du script)."
    )
    parser.add_argument("--separator", default=";")
    parser.add_argument("--encoding", default="utf-8-sig")
    parser.add_argument("--domain-column", default="domain")
    parser.add_argument("--meta-column", default="classification de meta")
    parser.add_argument("--gemini-column", default="classification de gemini")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    input_file = args.input.expanduser().resolve()
    output_dir = args.output_dir or (
        Path(__file__).resolve().parent / "Resultats analyse Book"
    )
    output_dir = output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    domain_col = args.domain_column
    meta_col = args.meta_column
    gemini_col = args.gemini_column

    df = pd.read_csv(
        input_file,
        sep=args.separator,
        encoding=args.encoding
    )

    print("Colonnes disponibles :", df.columns.tolist())

    required_columns = [domain_col, meta_col, gemini_col]
    missing_columns = [
        column for column in required_columns if column not in df.columns
    ]
    if missing_columns:
        raise ValueError(
            f"Colonnes manquantes : {missing_columns}. "
            f"Colonnes disponibles : {df.columns.tolist()}"
        )

    valid = df[required_columns].copy()
    for column in required_columns:
        valid[column] = valid[column].astype("string").str.strip()

    valid = valid.dropna(subset=required_columns)
    for column in required_columns:
        valid = valid[valid[column] != ""]
    valid = valid.reset_index(drop=True)

    if valid.empty:
        raise ValueError(
            "Aucune ligne complète ne contient un domaine et les deux classifications."
        )

    print("\n========== CORPUS ==========")
    print("Nombre de domaines analysés :", len(valid))
    print("Nombre de domaines uniques :", valid[domain_col].nunique())
    print("Nombre de doublons :", valid[domain_col].duplicated().sum())

    valid["Accord"] = valid[meta_col] == valid[gemini_col]
    accords = int(valid["Accord"].sum())
    desaccords = len(valid) - accords
    taux_accord = accords / len(valid) * 100
    taux_desaccord = desaccords / len(valid) * 100

    print("\n========== RÉSULTATS GÉNÉRAUX ==========")
    print(f"Accords : {accords} ({taux_accord:.2f} %)")
    print(f"Désaccords : {desaccords} ({taux_desaccord:.2f} %)")

    valid[valid["Accord"]].to_csv(
        output_dir / "domaines_en_accord.csv",
        sep=";", index=False, encoding="utf-8-sig"
    )
    valid[~valid["Accord"]].to_csv(
        output_dir / "domaines_en_desaccord.csv",
        sep=";", index=False, encoding="utf-8-sig"
    )

    frequences_gemini = (
        valid[gemini_col].value_counts()
        .rename_axis("Catégorie")
        .reset_index(name="Nombre de domaines")
    )
    frequences_meta = (
        valid[meta_col].value_counts()
        .rename_axis("Catégorie")
        .reset_index(name="Nombre de domaines")
    )

    print("\n========== RÉPARTITION DES CATÉGORIES ==========")
    print("\nClassification Gemini :")
    print(frequences_gemini.to_string(index=False))
    print("\nClassification Meta :")
    print(frequences_meta.to_string(index=False))

    frequences_gemini.to_csv(
        output_dir / "frequences_gemini.csv",
        sep=";", index=False, encoding="utf-8-sig"
    )
    frequences_meta.to_csv(
        output_dir / "frequences_meta.csv",
        sep=";", index=False, encoding="utf-8-sig"
    )

    disagreements_df = valid[~valid["Accord"]].copy()
    disagreements_df["Catégorie 1"] = disagreements_df[
        [gemini_col, meta_col]
    ].min(axis=1)
    disagreements_df["Catégorie 2"] = disagreements_df[
        [gemini_col, meta_col]
    ].max(axis=1)

    pairs = (
        disagreements_df
        .groupby(["Catégorie 1", "Catégorie 2"])
        .size()
        .reset_index(name="Nombre de domaines")
        .sort_values("Nombre de domaines", ascending=False)
    )
    if desaccords:
        pairs["Part des désaccords (%)"] = (
            pairs["Nombre de domaines"] / desaccords * 100
        ).round(2)
    else:
        pairs["Part des désaccords (%)"] = pd.Series(dtype=float)
    pairs["Part du corpus (%)"] = (
        pairs["Nombre de domaines"] / len(valid) * 100
    ).round(2)

    print("\n========== 30 PRINCIPAUX COUPLES DE DÉSACCORD ==========")
    print(pairs.head(30).to_string(index=False))
    pairs.to_csv(
        output_dir / "principaux_couples_desaccord.csv",
        sep=";", index=False, encoding="utf-8-sig"
    )

    directional = (
        disagreements_df
        .groupby([gemini_col, meta_col])
        .size()
        .reset_index(name="Nombre de domaines")
        .sort_values("Nombre de domaines", ascending=False)
    )
    if desaccords:
        directional["Part des désaccords (%)"] = (
            directional["Nombre de domaines"] / desaccords * 100
        ).round(2)
    else:
        directional["Part des désaccords (%)"] = pd.Series(dtype=float)
    directional["Part du corpus (%)"] = (
        directional["Nombre de domaines"] / len(valid) * 100
    ).round(2)

    print("\n========== PRINCIPAUX DÉSACCORDS DIRECTIONNELS ==========")
    print(directional.head(30).to_string(index=False))
    directional.to_csv(
        output_dir / "desaccords_directionnels.csv",
        sep=";", index=False, encoding="utf-8-sig"
    )

    matrix = pd.crosstab(
        valid[gemini_col],
        valid[meta_col],
        margins=True,
        margins_name="Total"
    )
    print("\n========== MATRICE DE COMPARAISON ==========")
    print(matrix.to_string())
    matrix.to_csv(
        output_dir / "matrice_comparaison.csv",
        sep=";", encoding="utf-8-sig"
    )

    print("\n========== EXEMPLES DE DOMAINES EN DÉSACCORD ==========")
    for _, pair in pairs.head(10).iterrows():
        category1 = pair["Catégorie 1"]
        category2 = pair["Catégorie 2"]
        examples = disagreements_df[
            (
                (disagreements_df[gemini_col] == category1) &
                (disagreements_df[meta_col] == category2)
            )
            |
            (
                (disagreements_df[gemini_col] == category2) &
                (disagreements_df[meta_col] == category1)
            )
        ]
        print(f"\n{category1} <-> {category2}")
        print("Nombre de domaines :", len(examples))
        print(
            examples[[domain_col, gemini_col, meta_col]]
            .head(10).to_string(index=False)
        )

    disagreements_df.to_csv(
        output_dir / "analyse_complete_desaccords.csv",
        sep=";", index=False, encoding="utf-8-sig"
    )

    print("\n========== BILAN FINAL ==========")
    print("Domaines analysés :", len(valid))
    print(f"Accords : {accords} ({taux_accord:.2f} %)")
    print(f"Désaccords : {desaccords} ({taux_desaccord:.2f} %)")
    print("\nFichiers exportés dans :", output_dir)


if __name__ == "__main__":
    main()
