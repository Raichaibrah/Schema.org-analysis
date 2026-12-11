# Pipeline WDC Multi-Niveaux - Analyse schema.org

## 🎯 Objectif

Extraire **TOUS** les types Schema.org du Web Data Commons (WDC) 2024-12, incluant :
- ✅ Classes principales (Airport, Hotel, Restaurant, etc.)
- ✅ Classes imbriquées découvertes dynamiquement (Airline dans Airport, Person dans Hotel, etc.)
- ✅ Index centralisé avec déduplication inter-fichiers

## 🚀 Démarrage rapide

```bash
# Exécute la pipeline complète, par lots, puis les analyses finales
python launch_pipeline.py
```

La découverte affiche les classes disponibles et une proposition de
configuration. La liste des classes traitées et les
batches restent définis dans `config.py`.

### Extraction indépendante et métriques des types imbriqués

`launch_pipeline.py` utilise un flux indépendant par fichier :
chaque fichier source est lu deux fois (types, puis propriétés), associé et
exporté avant que l'état temporaire soit supprimé. Aucune propriété n'est mise
en attente pour être associée à un type d'un autre fichier. Les CSV des
fichiers sont réunis ensuite par classe principale.

Par défaut, la racine des résultats est `WDC_Analysis/results/`. Elle peut être
modifiée avec `WDC_RESULTS_ROOT` ; le serveur utilise
`WDC_Analysis/results/independent/`. Pour chaque classe, le dossier contient
`csets.csv.gz`, `property_occurrences.csv.gz` et `nested_by_type/`, avec un
CSV gzip par type et un `manifest.json`. Les fichiers contiennent uniquement la
présence des propriétés, pas leurs valeurs. Les C-Sets principaux additionnent
les comptes par fichier et reposent sur l'hypothèse que les sujets ne se
répètent pas entre fichiers.

Les noms de fichiers des types trop longs sont remplacés par une empreinte
SHA-256 ; le manifeste conserve le nom complet du type. Un marqueur de cache
évite de réextraire une classe terminée lorsque ses sorties existent et que
ses entrées correspondent à l'empreinte enregistrée. Après une purge
documentée dans le marqueur, les entrées ne sont plus nécessaires à la reprise.
Pendant l'extraction d'une classe, un cache dans
`<classe>/.independent-file-cache-v1/` conserve aussi les résultats de chaque
fichier terminé. Une reprise ne réutilise un fichier que si son empreinte et
les fichiers produits correspondent au marqueur ; les associations restent
strictement limitées à chaque fichier. Ce cache est supprimé après la fusion
et l'enregistrement de la classe. Il occupe de l'espace disque supplémentaire
tant que la classe est en cours ; les classes terminées conservent leurs
résultats et leur marqueur, pas leur cache par fichier.

Chaque part WDC est retentée jusqu'à trois fois en cas d'échec de
téléchargement. Si une part reste indisponible, le téléchargement de la classe
échoue et son extraction est ignorée. L'extraction indépendante vérifie aussi
la présence des parts du lookup avant de démarrer. Seule exception : pour
`Person`, `part_1950.gz` et `part_1951.gz` sont ignorés après trois
téléchargements dont le contenu est invalide. Les erreurs réseau ou disque
et les autres fichiers manquants restent bloquants. Les noms ignorés sont
enregistrés dans `.independent_extraction_done.json` et signalés dans le journal :
les résultats de Person et les analyses qui les utilisent sont alors incomplets.

Chaque classe lourde est traitée dans un batch séparé, puis ses fichiers WDC et
bases SQLite sont purgés après une extraction réussie, l'extraction utilise jusqu'à quatre processus en parallèle, chacun avec son propre état temporaire et cache de
fichier. Les classes légères restent séquentielles par fichier.
La fusion attend tous les fichiers et conserve leur ordre d'origine ; en cas
d'échec, les caches des fichiers terminés restent disponibles pour la reprise.
Le parallélisme augmente les besoins temporaires en disque et en mémoire.
La fusion et l'agrégation acceptent les champs CSV jusqu'à la limite maximale
du parseur Python sur la plateforme, sans tronquer les données ; leur taille
reste soumise aux ressources disponibles.

Après tous les lots, la phase `aggregate_nested_pipeline.py` rassemble les
types imbriqués de toutes les classes principales. Les URI de sujet répétées
entre classes sont dédupliquées, leurs propriétés réunies ; les nœuds anonymes
restent distincts par classe et fichier source. Pour chaque type, le dossier
`ALL_NESTED/<type>/` contient `presence.csv.gz`, `csets.csv.gz` et
`property_occurrences.csv.gz`.

Les nouveaux CSV produits par le parcours principal sont compressés
individuellement en gzip et lus en flux.
Le lanceur exécute ensuite la cohérence globale, la complétude imbriquée,
AvP/coverage et AQS. Les résultats des types imbriqués sont aussi conservés :

- `global/nested_type_completeness.csv.gz` ;
- `global/metrics_nested_types_top_15.csv.gz` ;
- `global/aqs_by_nested_type.csv.gz`.
- `global/top20_nested_completeness.tex` et
  `global/top20_nested_type_completeness.tex`.

Les sorties correspondantes par type sont dans `ALL_NESTED/<type>/`.
Pour isoler les résultats d'une exécution, choisir une racine distincte avec
`WDC_RESULTS_ROOT`.

## 📊 Architecture

### Vue d'ensemble

```
1. Découverte informative des classes WDC
2. Pour chaque batch configuré : téléchargement et extraction par fichier
3. Fusion des sorties des fichiers par classe principale
4. Agrégation dédupliquée des types imbriqués dans ALL_NESTED
5. Analyse globale, complétude imbriquée, AvP/coverage, puis AQS
```

## 📁 Structure des fichiers

```
<racine des résultats>/
├── Airport/
│   ├── csets.csv.gz
│   ├── property_occurrences.csv.gz
│   └── nested_by_type/
│       ├── manifest.json
│       └── <un fichier CSV par type>
├── Hotel/
│   └── ...
├── ALL_NESTED/
│   ├── manifest.json
│   └── <un dossier par type>
│       ├── presence.csv.gz
│       ├── csets.csv.gz
│       └── property_occurrences.csv.gz
├── ANALYSIS/
│   ├── analysis_report.json
│   ├── metrics.csv.gz
│   └── SUMMARY.txt
└── global/
    ├── nested_type_completeness.csv.gz
    ├── metrics_nested_types_top_15.csv.gz
    └── aqs_by_nested_type.csv.gz
```

## 🔍 Fichiers principaux

| Fichier | Rôle |
|---------|------|
| `config.py` | Configuration des classes (URL WDC, chemins locaux) |
| `download.py` | Téléchargement des fichiers WDC |
| `extraction_utils.py` | Fonctions partagées de lecture WDC et de gestion des entrées |
| `discover_wdc_classes.py` | Découverte automatique des classes disponibles |
| `independent_file_extraction.py` | Extraction en deux passes, fichier source par fichier source |
| `merge_file_extractions.py` | Regroupement des sorties par classe principale |
| `aggregate_nested_types.py` | Agrégation dédupliquée des types imbriqués |
| `aggregate_nested_pipeline.py` | Orchestration de l'agrégation des types imbriqués |
| `export_extraction_results.py` | Export des C-Sets et types imbriqués après extraction |
| `csv_storage.py` | Lecture compatible CSV/gzip et écriture des CSV compressés |
| `type_summaries.py` | Résumés statistiques par type pour l'analyse globale |
| `analyze_global_types.py` | Analyse et rapports des types agrégés |
| `launch_pipeline.py` | Lance les lots, l'agrégation et toutes les analyses |
| `test_pipeline_extraction.py` | Tests d'extraction, de fusion, de cache et de pipeline |

Dans `type_summaries.py`, `TypeSummary` décrit les statistiques d'un type entier ;

Dans le code, `export_file_extraction_results` exporte les résultats d'un
fichier, `load_aggregated_type_summaries` lit les statistiques agrégées et
`add_type_summary` ajoute un résumé à la collection. Le nettoyage
`clean_data_directory_intermediates` parcourt tout le répertoire de données,
pas seulement le batch courant.

## 🔧 Utilisation détaillée

Pour lancer le parcours complet, exécuter :

```bash
python launch_pipeline.py
```

Le manifest `ALL_NESTED/manifest.json` associe chaque nom de type à son
répertoire réel (encodé pour éviter les noms de fichiers incompatibles), aux
classes principales sources et au nombre d'entités.

```python
import json
from pathlib import Path

import pandas as pd
from csv_storage import require_csv

root = Path("WDC_Analysis/results/ALL_NESTED")  # Adapter si WDC_RESULTS_ROOT est défini
manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
airline_dir = root / manifest["types"]["Airline"]["directory"]
airlines = pd.read_csv(require_csv(airline_dir / "presence.csv"))
print(f"Présences Airline: {len(airlines):,}")
```

---

**Version:** 1.0
