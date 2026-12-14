# Pipeline WDC multi-niveaux : analyse des données Schema.org

## 🎯 Objectif

Cette pipeline permet d'extraire les types Schema.org présents dans le Web Data Commons (WDC) 2024-12.

Elle prend en compte :
- Les classes principales, comme Airport, Hotel, Restaurant, etc.
- Les types imbriqués découverts au cours de l'extraction, comme Airline dans Airport ou Person dans Hotel.
- Les entités présentes dans plusieurs classes, avec une déduplication lors de l'agrégation.

L'objectif est de disposer d'un ensemble de données regroupant les informations sur les différents types et leurs propriétés.

## 🚀 Lancer la pipeline

Pour lancer l'ensemble du traitement :

```bash
python launch_pipeline.py
```

Au démarrage, le programme affiche les classes disponibles dans le WDC et propose une configuration. Les classes à traiter et leur répartition en lots sont définies dans `config.py`.

## ⚙️ Fonctionnement général

Le traitement se déroule en plusieurs étapes :

1. **Découverte des classes :** identification des classes disponibles dans le WDC.
2. **Extraction :** téléchargement et traitement des fichiers de chaque classe.
3. **Fusion :** regroupement des résultats des différents fichiers par classe principale.
4. **Agrégation :** rassemblement des types imbriqués trouvés dans les différentes classes, avec déduplication des entités.
5. **Analyse :** calcul des métriques et génération des rapports.

L'extraction est réalisée fichier par fichier, en deux passes : une première pour identifier les types et une seconde pour récupérer les propriétés qui leur sont associées.

Les résultats sont ensuite regroupés par classe principale. Les types imbriqués sont également conservés et regroupés dans un répertoire commun `ALL_NESTED`.

La pipeline utilise des fichiers compressés au format gzip pour limiter l'espace de stockage. Elle intègre également un système de cache permettant de reprendre un traitement interrompu sans recommencer les fichiers déjà traités.

Les classes volumineuses sont réparties en lots et peuvent être traitées en parallèle.

**À noter :** pour les C-Sets des classes principales, les comptes des différents fichiers sont additionnés en supposant qu'un même sujet n'apparaît pas dans plusieurs fichiers. Pour les types imbriqués, les URI répétées entre classes sont dédupliquées et leurs propriétés regroupées.

## 📁 Organisation des résultats

Par défaut, les résultats sont enregistrés dans `WDC_Analysis/results/`. Ce chemin peut être modifié avec la variable d'environnement `WDC_RESULTS_ROOT`.

La structure générale est la suivante :

```text
results/
│
├── Airport/
│   ├── csets.csv.gz
│   ├── property_occurrences.csv.gz
│   └── nested_by_type/
│
├── Hotel/
│   └── ...
│
├── ALL_NESTED/
│   ├── manifest.json
│   └── <un dossier par type>
│       ├── presence.csv.gz
│       ├── csets.csv.gz
│       └── property_occurrences.csv.gz
│
├── ANALYSIS/
│   ├── analysis_report.json
│   ├── metrics.csv.gz
│   └── SUMMARY.txt
│
└── global/
    ├── nested_type_completeness.csv.gz
    ├── metrics_nested_types_top_15.csv.gz
    └── aqs_by_nested_type.csv.gz
```

Chaque classe principale possède ses propres résultats. Les types imbriqués sont regroupés dans `ALL_NESTED`, ce qui permet de les retrouver indépendamment de leur classe d'origine.

Le fichier `manifest.json` permet de retrouver les informations associées à chaque type, notamment son répertoire, les classes dont il provient et le nombre d'entités.

## 📊 Analyses produites

Une fois les extractions et les agrégations terminées, la pipeline lance automatiquement plusieurs analyses :

- Vérification de la cohérence globale des données.
- Analyse de la complétude des types imbriqués.
- Calcul des métriques AvP et Coverage.
- Calcul des métriques AQS.

Les principaux résultats sont enregistrés dans `ANALYSIS/` et `global/`.

Les résultats détaillés des types imbriqués sont également disponibles dans `ALL_NESTED/`.

## 🔍 Principaux fichiers du projet

| Fichier | Description |
|---|---|
| `config.py` | Configuration des classes et des chemins. |
| `download.py` | Téléchargement des fichiers WDC. |
| `discover_wdc_classes.py` | Découverte des classes disponibles. |
| `independent_file_extraction.py` | Extraction des types et propriétés. |
| `merge_file_extractions.py` | Fusion des résultats par classe. |
| `aggregate_nested_types.py` | Agrégation des types imbriqués. |
| `aggregate_nested_pipeline.py` | Lancement de l'agrégation. |
| `analyze_global_types.py` | Analyses globales et génération des rapports. |
| `launch_pipeline.py` | Lancement de l'ensemble de la pipeline. |
| `test_pipeline_extraction.py` | Tests de l'extraction et du traitement des données. |

## 🔧 Exemple : accéder aux données d'un type imbriqué

Le manifeste central permet de retrouver facilement les données d'un type.

Par exemple, pour récupérer les entités de type `Airline` :

```python
import json
from pathlib import Path

import pandas as pd
from csv_storage import require_csv

root = Path("WDC_Analysis/results/ALL_NESTED")

manifest = json.loads(
    (root / "manifest.json").read_text(encoding="utf-8")
)

airline_dir = root / manifest["types"]["Airline"]["directory"]

airlines = pd.read_csv(
    require_csv(airline_dir / "presence.csv")
)

print(f"Présences Airline : {len(airlines):,}")
```

Cet exemple montre comment accéder aux données d'un type imbriqué sans avoir à connaître directement le nom de son dossier.

---

**Version :** 1.0