# Analyse Schema.org / WDC

Ce projet analyse les données WebDataCommons (WDC 2024-12) selon les classes Schema.org : téléchargement,
extraction indépendante par fichier, C-Sets, métriques (coverage, AvP, AQS, complétude imbriquée).

Pour le détail de l'architecture, des formules et de la structure des résultats, voir
[README_PIPELINE.md](README_PIPELINE.md).

## Prérequis

- Python 3.10 ou supérieur.
- Dépendances du projet :

```powershell
pip install -r requirements.txt
```

## Lancer le pipeline complet

```powershell
python launch_pipeline.py
```

Ce script enchaîne : découverte des classes, téléchargement (avec retry par part), extraction indépendante par
batch, agrégation des types imbriqués, puis les analyses finales (`analyze_global_types.py`, `nested_completeness.py`,
`metrics.py`, `aqs.py`).

## Étapes optionnelles / manuelles

- `python upset_plot.py --classes <Nom>` : génère un UpSet plot pour une classe déjà extraite.
- `python domain_classification.py` / `python domain_families.py` : classification des domaines par familles via
  l'API Gemini (nécessite `GEMINI_API_KEY`, ou `GOOGLE_API_KEY` à défaut). Étape indépendante, non lancée
  automatiquement par `launch_pipeline.py`. La classification est un essai non abouti ; son utilisation dépend
  du modèle choisi et des crédits, quotas et limites disponibles pour le compte API.

## Résultats

Par défaut, la racine des résultats est `WDC_Analysis/results/`. La variable
`WDC_RESULTS_ROOT` permet de la remplacer ; le serveur utilise
`WDC_Analysis/results/independent/`.

- `<racine>/<Classe>/` : C-Sets, occurrences de propriétés et types imbriqués par classe.
- `<racine>/ALL_NESTED/` : agrégation dédupliquée des types imbriqués.
- `<racine>/ANALYSIS/` : synthèse des types et cohérence globale.
- `<racine>/global/` : métriques par classe et par type imbriqué.

## Tests

```powershell
python -m unittest test_pipeline_extraction
```