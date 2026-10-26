# Pipeline Complète WDC - Analyse Structurelle avec C-Sets et Cohérence

## 🎯 Objectif Global

Extraire, analyser et mesurer la **structuredness** (cohérence) d'un dataset RDF massif (WDC Schema.org 2024-12).

---

## 📊 Architecture Complète (6 Étapes)

### **Étape 1-5 : Extraction Multi-Niveaux** (couvertes)
- Découverte automatique des classes
- Téléchargement des fichiers WDC
- Extraction multi-niveaux (classes principales)
- Extraction standard (classes secondaires)
- Fusion centralisée en index globale

### **Étape 6 : Analyse avec C-Sets** (NOUVEAU)

```
ALL_TYPES/ (résultats extraction)
  ├─ Airline_global.csv
  ├─ Organization_global.csv
  └─ Person_global.csv
        ↓
    main.py
        ↓
    csets.py (ConceptSetCollection)
        ↓
    1. Charger chaque CSV
    2. Construire C-Set pour chaque type
    3. Calculer métriques
    4. Calculer poids WT(T)
    5. Calculer cohérence globale CH(T,D)
        ↓
    ANALYSIS/
      ├─ analysis_report.json
      ├─ metrics.csv
      └─ SUMMARY.txt
```

---

## 📐 Formalisme Mathématique

### **Concept Set Ĉ(T, D)**

Représentation formelle d'un type T dans un dataset D :

```
Ĉ(T, D) = {
    type: T ∈ Schema.org
    
    Éléments principaux:
    ├─ P(T)              = {propriétés du type T}
    ├─ I(T, D)           = {instances de T dans D}
    ├─ |P(T)|            = nombre de propriétés
    ├─ |I(T, D)|         = nombre d'instances
    
    Métriques:
    ├─ property_completeness = Σ(propriétés remplies) / |I(T,D)|
    ├─ coverage CV(T, D)     = property_completeness / |P(T)|
    └─ weight WT(T)          = (|P(T)| + |I(T,D)|) / Σ(...)
}
```

### **Coverage CV(T, D)**

Mesure la structuredness d'un type T dans un dataset D :

```
CV(T, D) = sum(propriétés_remplies) / (|P(T)| × |I(T, D)|)

Interprétation:
  1.0 = parfaitement structuré (toutes les propriétés remplies partout)
  0.0 = pas structuré (aucune propriété remplie)
  0.5 = moyennement structuré (50% des propriétés remplies en moyenne)
```

### **Weight WT(T)**

Poids du type T dans la formule de cohérence globale :

```
WT(CV(T, D)) = (|P(T)| + |I(T, D)|) / Σ(|P(T')| + |I(T', D)|))
                pour tous les T' ∈ T

Raisonnement:
  • Types avec plus de propriétés → plus de poids
  • Types avec plus d'instances → plus de poids
  • Bonus combiné: (properties + entities) / total

Exemple:
  - Airline: 50 propriétés, 1M instances → poids ~0.15
  - Person: 200 propriétés, 10M instances → poids ~0.45
```

### **Cohérence Globale CH(T, D)**

Mesure la structuredness de TOUT le dataset :

```
CH(T, D) = Σ WT(CV(T, D)) × CV(T, D)
           pour tous les T ∈ T

Range: [0, 1]

Interprétation:
  1.0 = dataset parfaitement structuré
  0.0 = dataset pas structuré
  
Exemple:
  Si 3 types avec:
    - Type A: WT=0.3, CV=0.9 → 0.27
    - Type B: WT=0.4, CV=0.7 → 0.28
    - Type C: WT=0.3, CV=0.5 → 0.15
  CH = 0.27 + 0.28 + 0.15 = 0.70 (70% structuré)
```

---

## 🛠️ Implémentation

### **Module csets.py**

```python
# Classe ConceptSet
C(type_name, type_uri, properties, entity_count, property_count)
  ├─ compute_metrics()           # Calcule CV et completeness
  ├─ to_dict()                   # Export JSON
  └─ __str__()                   # Affichage

# Classe ConceptSetCollection
collection(dataset_name)
  ├─ load_from_csv()             # Charger un type
  ├─ compute_weights()           # Calculer WT(T)
  ├─ compute_coherence()         # Calculer CH(T,D)
  ├─ to_dataframe()              # Export DataFrame
  ├─ summary()                   # Résumé stats
  └─ __str__()                   # Affichage
```

### **Script main.py**

```python
def main():
    # 1. Charger tous les C-sets depuis ALL_TYPES/
    collection = load_all_types_from_extraction()
    
    # 2. Calculer automatiquement:
    #    - Métriques pour chaque type
    #    - Poids WT(T)
    #    - Cohérence globale CH(T,D)
    collection.compute_weights()
    coherence = collection.compute_coherence()
    
    # 3. Générer rapports
    analysis = analyze_collection(collection)
    generate_report(collection, analysis)
```

**Usage :**
```bash
python main.py
```

---

## 📊 Résultats Attendus

### **1. analysis_report.json**
```json
{
  "summary": {
    "dataset": "WDC_2024-12_Global",
    "type_count": 47,
    "total_entities": 125000000,
    "avg_entities_per_type": 2659574,
    "avg_properties_per_type": 23.4,
    "avg_coverage": 0.456,
    "coherence": 0.623
  },
  "top_entities": [...],
  "top_properties": [...],
  "cross_domain_types": [
    {
      "type": "Airline",
      "entity_count": 45000,
      "property_count": 12,
      "coverage": 0.876,
      "sources": ["Airport", "Hotel", "Restaurant"]
    }
  ]
}
```

### **2. metrics.csv**
```
type,entity_count,property_count,coverage,weight,sources
Airline,45000,12,0.876,0.08,Airport;Hotel;Restaurant
Organization,234000,45,0.654,0.15,Airport;Hotel;Restaurant;Book
Person,123000,28,0.567,0.10,Airport;Hotel;Restaurant
...
```

### **3. SUMMARY.txt**
```
ConceptSetCollection: WDC_2024-12_Global
  Types: 47
  Total Entities: 125,000,000
  Avg Entities/Type: 2,659,574
  Avg Properties/Type: 23.4
  Avg Coverage: 0.456
  Coherence: 0.623
```

---

## 🔗 Intégration avec la Pipeline Existante

```
├── 1-5. Extraction      → ALL_TYPES/*.csv
│
├── 6. Analysis
│        └─ main.py
│           └─ csets.py
│              ├─ ConceptSet
│              └─ ConceptSetCollection
│                 ├─ load_from_csv()
│                 ├─ compute_weights()
│                 ├─ compute_coherence()
│                 └─ generate_report()
│
└── Output: ANALYSIS/
    ├─ analysis_report.json (formules + résultats)
    ├─ metrics.csv (tableau)
    └─ SUMMARY.txt (résumé)
```

---

## ⏭️ Prochaines Étapes (Skippées)

- ❌ Analyse par famille de domaines (SKIP pour l'instant)
- ⏸️ Comparaison inter-datasets (WDC 2020 vs 2024, etc.)
- ⏸️ Visualisations (plots de cohérence par type)

---

## 🚀 Commande Complète

```bash
# Étapes 1-5: Extraction
python discover_wdc_classes.py
python download.py --classes all
python extraction.py --classes all --nested
python merge_nested_types.py

# Étape 6: Analyse
python main.py

# Résultats
ls WDC_Analysis/results/ANALYSIS/
```

---

## 📚 Formules de Référence

| Formule | Équation |
|---------|----------|
| **Coverage** | CV(T, D) = Σ(propriétés_remplies) / \|P(T)\| × \|I(T,D)\| |
| **Weight** | WT(T) = (\|P(T)\| + \|I(T,D)\|) / Σ(...) |
| **Coherence** | CH(T, D) = Σ WT(T) × CV(T, D) |
| **Completeness** | Avg_props_per_entity / max_properties |

---

**Version:** 1.0  
**Date:** 2026-10-26
