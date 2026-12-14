# Analyse Schema.org / WDC

Ce projet porte sur l'analyse des données du **Web Data Commons (WDC 2024-12)** à partir des classes Schema.org.

Il permet de télécharger et traiter les données, d'extraire les types et leurs propriétés, puis de calculer différentes métriques : C-Sets, Coverage, AvP, AQS et complétude des types imbriqués.

Pour plus de détails sur le fonctionnement de la pipeline et les résultats produits, consulter [README_PIPELINE.md](README_PIPELINE.md).

## Prérequis

- Python 3.10 ou supérieur.
- Les dépendances du projet :

```powershell
pip install -r requirements.txt
```

## Lancer le projet

Pour exécuter l'ensemble du traitement :

```powershell
python launch_pipeline.py
```

Ce script lance automatiquement les différentes étapes :

1. Découverte des classes disponibles.
2. Téléchargement des fichiers WDC.
3. Extraction des données par classe et par fichier.
4. Regroupement des résultats et agrégation des types imbriqués.
5. Calcul des métriques et génération des rapports.

## Autres scripts

Certains traitements peuvent être lancés séparément :

- `python upset_plot.py --classes <Nom>` : génère un graphique UpSet pour une classe déjà extraite.
- `python domain_classification.py` : lance la classification des domaines avec l'API Gemini.
- `python domain_families.py` : lance la classification des domaines par familles.

Les deux scripts de classification sont indépendants de la pipeline principale et ne sont pas exécutés automatiquement.

Ils nécessitent une clé API (`GEMINI_API_KEY` ou `GOOGLE_API_KEY`). Cette partie reste expérimentale et les résultats obtenus dépendent notamment du modèle utilisé et des limites du compte API.

Le dossier [Test classification](Test%20classification/) contient les données, scripts, résultats et rapport de l'étude de classification des domaines. Voir son [README](Test%20classification/README.md) pour plus de détails.

## Résultats

Par défaut, les résultats sont enregistrés dans `WDC_Analysis/results/`.

Il est possible de modifier ce chemin avec la variable d'environnement `WDC_RESULTS_ROOT`. Sur le serveur, le répertoire utilisé est `WDC_Analysis/results/independent/`.

Les principaux dossiers sont :

- `<racine>/<Classe>/` : résultats de chaque classe, avec les C-Sets, les propriétés et les types imbriqués.
- `<racine>/ALL_NESTED/` : résultats regroupés des types imbriqués.
- `<racine>/ANALYSIS/` : synthèses et vérifications globales.
- `<racine>/global/` : métriques et résultats des analyses.

## Tests

Pour exécuter les tests de la pipeline :

```powershell
python -m unittest test_pipeline_extraction
```