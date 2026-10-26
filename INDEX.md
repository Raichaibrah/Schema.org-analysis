# Index Complet - Pipeline WDC Analysis schema.org

## 📚 Fichiers par Catégorie

### 🔧 **Core Modules**
| Fichier | Rôle | Input | Output |
|---------|------|-------|--------|
| `config.py` | Configuration centralisée | - | CLASSES dict, paths |
| `download.py` | Téléchargement WDC | URLs WDC | `.gz` files |
| `extraction.py` | Extraction entités | `.gz` files | `*_nested.csv` |
| `csets.py` | C-Sets (formalisme) | CSVs | ConceptSet objects |
| `main.py` | Pipeline analyse | `*_global.csv` | Reports JSON/CSV/TXT |

### 🔍 **Discovery & Merge**
| Fichier | Rôle |
|---------|------|
| `discover_wdc_classes.py` | Scrape WDC → toutes les classes |
| `merge_nested_types.py` | Fusionne types imbriqués → index globale |
| `orchestrate_pipeline.py` | Orchestre les étapes 1-5 (optionnel) |

### 📖 **Documentation**
| Fichier | Contenu |
|---------|---------|
| `FORMALISM.md` | Définitions formelles (C-Sets, métriques) |
| `ARCHITECTURE.md` | Diagramme 6 étapes, structure fichiers |
| `PIPELINE_COMPLETE.md` | Formalisme + implémentation + formules |
| `README_PIPELINE.md` | Guide d'utilisation |
| `GUIDE_EXECUTION.py` | Guide interactif |
| `INDEX.md` | Cet fichier |

---

## 🚀 Exécution Complète (Quick Start)

```bash
# Mode interactif (recommandé)
python GUIDE_EXECUTION.py

# OU manuelle:
python discover_wdc_classes.py       # Étape 0: Découverte
python download.py --classes all     # Étape 1: Téléchargement
python extraction.py --classes all --nested  # Étape 2: Extraction
python merge_nested_types.py          # Étape 3: Fusion
python main.py                        # Étape 4: Analyse
```

---

## 📊 6 Étapes de la Pipeline

### **Étape 0: Découverte**
```
discover_wdc_classes.py
  ├─ Scrape https://webdatacommons.org/...
  ├─ Teste disponibilité de chaque classe
  └─ Génère: config_all_classes.py
```

### **Étape 1: Téléchargement**
```
download.py --classes all
  ├─ Input: CLASSES dict (config.py)
  ├─ Download: lookup.csv + quads.nq.gz
  ├─ Reprise auto après interruption
  └─ Output: WDC_Analysis/data/{ClassName}/
```

### **Étape 2: Extraction Multi-Niveaux**
```
extraction.py --classes all --nested
  ├─ Passe 1: Identifier TOUS les rdf:type
  ├─ Passe 2: Extraire propriétés Schema.org
  ├─ Par classe: Airport_nested.csv, Airline_nested.csv, etc.
  └─ Output: WDC_Analysis/results/{ClassName}/
```

### **Étape 3: Fusion Centralisée**
```
merge_nested_types.py
  ├─ Parcourir TOUS les *_nested.csv
  ├─ Fusionner par type
  ├─ Dédupliquer par subject (URI)
  ├─ Garder traçabilité (sources)
  └─ Output: WDC_Analysis/results/ALL_TYPES/
      ├─ Airline_global.csv
      ├─ Organization_global.csv
      ├─ Person_global.csv
      └─ manifest.json
```

### **Étape 4: Analyse (C-Sets)**
```
main.py
  ├─ Charger ALL_TYPES/*.csv
  ├─ Construire ConceptSetCollection
  ├─ Pour chaque type T:
  │  ├─ Charger propriétés P(T)
  │  ├─ Compter instances I(T, D)
  │  ├─ Calculer Coverage CV(T, D)
  │  └─ Ajouter à collection
  │
  ├─ Calculer poids WT(T)
  ├─ Calculer Cohérence CH(T, D)
  └─ Output: WDC_Analysis/results/ANALYSIS/
      ├─ analysis_report.json
      ├─ metrics.csv
      └─ SUMMARY.txt
```

---

## 📐 Formules Clés

### **Coverage CV(T, D)**
Mesure la structuredness d'un type T :
```
CV(T, D) = sum(propriétés_remplies) / (|P(T)| × |I(T, D)|)
```

### **Weight WT(T)**
Poids du type T dans la cohérence globale :
```
WT(T) = (|P(T)| + |I(T, D)|) / Σ(|P(T')| + |I(T', D)|))
```

### **Coherence CH(T, D)**
Structuredness du DATASET entier :
```
CH(T, D) = Σ WT(T) × CV(T, D)   [Range: 0-1]
```

Voir `PIPELINE_COMPLETE.md` pour détails complets.

---

## 📁 Structure des Résultats

```
WDC_Analysis/
├── data/
│   ├── Airport/          # Fichiers WDC
│   ├── Hotel/
│   ├── Airline/
│   └── ... (toutes les classes)
│
└── results/
    ├── Airport/          # Résultats extraction
    │   ├── Airport_nested.csv
    │   ├── Airline_nested.csv
    │   ├── Organization_nested.csv
    │   └── extraction_state.sqlite
    │
    ├── Hotel/
    │   ├── Hotel_nested.csv
    │   ├── Airline_nested.csv
    │   └── ...
    │
    ├── ALL_TYPES/        # INDEX CENTRALISÉE
    │   ├── Airline_global.csv (dedupliqué)
    │   ├── Organization_global.csv
    │   ├── Person_global.csv
    │   └── manifest.json
    │
    └── ANALYSIS/         # RAPPORTS FINAUX
        ├── analysis_report.json  (formules + stats)
        ├── metrics.csv           (tableau complet)
        └── SUMMARY.txt           (résumé court)
```

---

## 💡 Cas d'Usage

### **Q1: Quels types existent dans le WDC?**
→ `merge_nested_types.py` → `manifest.json` → `types: {...}`

### **Q2: Combien d'entités par type?**
→ `main.py` → `metrics.csv` → colonne `entity_count`

### **Q3: Types les plus "structurés"?**
→ `main.py` → `metrics.csv` trié par `coverage` DESC

### **Q4: Types "cross-domain" (dans plusieurs classes)?**
→ `main.py` → `analysis_report.json["cross_domain_types"]`

### **Q5: Cohérence globale du dataset?**
→ `main.py` → `analysis_report.json["summary"]["coherence"]`

---

## 🎯 Clés Conceptuelles

### **C-Set (Concept Set)**
Représentation formelle d'un type + ses propriétés + ses instances

### **Coverage**
% de propriétés remplies en moyenne pour un type
(aussi appelé "structuredness")

### **Coherence**
Score global [0-1] du dataset
Calculé comme moyenne pondérée des coverages

### **Cross-Domain Type**
Type trouvé dans plusieurs classes principales
(ex: Airline dans Airport ET Hotel)

---

## ✅ Checklist d'Exécution

```
□ Étape 0: python discover_wdc_classes.py
  → Génère config_all_classes.py
  
□ Étape 1: python download.py --classes all
  → Crée WDC_Analysis/data/
  
□ Étape 2: python extraction.py --classes all --nested
  → Crée WDC_Analysis/results/{ClassName}/
  
□ Étape 3: python merge_nested_types.py
  → Crée WDC_Analysis/results/ALL_TYPES/
  → Affiche statistiques cross-domain
  
□ Étape 4: python main.py
  → Crée WDC_Analysis/results/ANALYSIS/
  → Affiche cohérence globale

✅ DONE: Voir résultats dans WDC_Analysis/results/ANALYSIS/
```

---

## 📖 Pour Approfondir

| Sujet | Fichier |
|-------|---------|
| Définitions mathématiques | `FORMALISM.md` |
| Architecture 6 étapes | `ARCHITECTURE.md` |
| Implémentation + formules | `PIPELINE_COMPLETE.md` |
| Guide d'utilisation | `README_PIPELINE.md` |
| Guide interactif | `GUIDE_EXECUTION.py` |

---

## 🛑 Limitation Connues

- ❌ Analyse par famille de domaines (SKIPPÉE)
- ⏸️ Pas de comparaison inter-versions WDC
- ⏸️ Pas de visualisations graphiques (pour l'instant)

---

**Dernière mise à jour:** 2026-10-26  
**Version:** 1.0 Complete
