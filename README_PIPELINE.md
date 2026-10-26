# Pipeline WDC Multi-Niveaux - Analyse schema.org

## 🎯 Objectif

Extraire **TOUS** les types Schema.org du Web Data Commons (WDC) 2024-12, incluant :
- ✅ Classes principales (Airport, Hotel, Restaurant, etc.)
- ✅ Classes imbriquées découvertes dynamiquement (Airline dans Airport, Person dans Hotel, etc.)
- ✅ Index centralisé avec déduplication inter-fichiers

## 🚀 Démarrage rapide

```bash
# Guide interactif (recommandé)
python GUIDE_EXECUTION.py

# OU exécutez les étapes manuellement :
python discover_wdc_classes.py
python download.py --classes all
python extraction.py --classes all --nested
python merge_nested_types.py
```

## 📊 Architecture

Voir [ARCHITECTURE.md](ARCHITECTURE.md) pour le diagramme complet du pipeline.

### Vue d'ensemble

```
1. DÉCOUVERTE
   └─ Scrape WDC → toutes les classes disponibles

2. STRATIFICATION
   ├─ Classes principales (définies) : Airport, Hotel, Restaurant, ...
   └─ Classes secondaires (découvertes) : Airline, Organization, Person, ...

3. TÉLÉCHARGEMENT
   └─ Tous les fichiers WDC pour toutes les classes

4. EXTRACTION MULTI-NIVEAUX
   ├─ Classe principale (ex: Airport)
   │  └─ Extrait Airport + tous les types trouvés
   └─ Classe secondaire (ex: Airline)
      └─ Extrait uniquement Airline

5. FUSION CENTRALISÉE
   └─ Consolide Airline_global.csv = données de Airport + Hotel + ...
```

## 📁 Structure des fichiers

```
WDC_Analysis/
├── data/                      # Fichiers WDC téléchargés
│   ├── Airport/
│   ├── Hotel/
│   ├── Airline/
│   └── ... (toutes les classes)
│
└── results/                   # Résultats extraits
    ├── Airport/
    │   ├── Airport_nested.csv         # Entités Airport
    │   ├── Airline_nested.csv         # Airline trouvés dans Airport
    │   ├── Organization_nested.csv
    │   └── extraction_state.sqlite
    │
    ├── Hotel/
    │   ├── Hotel_nested.csv
    │   ├── Airline_nested.csv         # Différentes données!
    │   └── ...
    │
    ├── ALL_TYPES/                     # INDEX CENTRALISÉ
    │   ├── Airline_global.csv         # Airline dedupliqué de tout
    │   ├── Organization_global.csv
    │   ├── Person_global.csv
    │   ├── manifest.json              # Métadonnées
    │   └── ... (tous les types trouvés)
    │
    └── pipeline_report.json
```

## 🔍 Fichiers principaux

| Fichier | Rôle |
|---------|------|
| `config.py` | Configuration des classes (URL WDC, chemins locaux) |
| `download.py` | Téléchargement des fichiers WDC |
| `extraction.py` | Extraction des entités (classique + multi-niveaux) |
| `discover_wdc_classes.py` | Découverte automatique des classes disponibles |
| `merge_nested_types.py` | Fusion centralisée des types imbriqués |
| `GUIDE_EXECUTION.py` | Guide interactif du pipeline |

## 🔧 Utilisation détaillée

### 1. Découvrir les classes disponibles

```bash
python discover_wdc_classes.py
```

Génère `config_all_classes.py` avec toutes les classes trouvées.

### 2. Télécharger les données

```bash
python download.py --classes all
```

### 3. Extraction multi-niveaux

```bash
python extraction.py --classes all --nested
```

### 4. Fusion centralisée

```bash
python merge_nested_types.py
```

## 📊 Analyse des résultats

### Explorer le manifest

```python
import json

with open("WDC_Analysis/results/ALL_TYPES/manifest.json") as f:
    manifest = json.load(f)

print(manifest["total_types"])  # nombre total de types
```

### Charger les CSVs globaux

```python
import pandas as pd

airlines = pd.read_csv("WDC_Analysis/results/ALL_TYPES/Airline_global.csv")
print(f"Total Airlines: {len(airlines):,}")
```

---

**Version:** 1.0
