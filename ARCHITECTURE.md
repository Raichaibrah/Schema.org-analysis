"""
ARCHITECTURE DU PIPELINE WDC MULTI-NIVEAUX
============================================

📊 FLUX GLOBAL:

1️⃣  DÉCOUVERTE
    discover_wdc_classes.py
    └─ Scrape WDC → liste ALL_CLASSES
    └─ Output: config_all_classes.py

2️⃣  STRATIFICATION
    CLASSES (config.py)
    ├─ PRIMARY: Airport, Hotel, Restaurant... (définies manuellement)
    └─ SECONDARY: Airline, Organization, Person... (découvertes)

3️⃣  TÉLÉCHARGEMENT
    download.py --classes ALL_CLASSES
    └─ Tous les fichiers WDC (peut être plusieurs TB)
    └─ Output: WDC_Analysis/data/{ClassName}/

4️⃣  EXTRACTION - PHASE 1 : CLASSES PRINCIPALES
    extraction.py --classes PRIMARY --nested
    
    Pour chaque PRIMARY (ex: Airport):
    ├─ Passe 1: Identifier TOUS les rdf:type
    │           (Airport, Airline, Organization, Person, etc.)
    │
    ├─ Passe 2: Extraire propriétés par type
    │
    └─ Output: WDC_Analysis/results/Airport/
        ├─ Airport_nested.csv (entités Airport)
        ├─ Airline_nested.csv  (entités Airline trouvées)
        ├─ Organization_nested.csv
        ├─ Person_nested.csv
        └─ ... tous les types rencontrés

5️⃣  EXTRACTION - PHASE 2 : CLASSES SECONDAIRES
    extraction.py --classes SECONDARY --db
    
    Pour chaque SECONDARY (ex: Airline seule):
    ├─ Extraction standard du type Airline
    └─ Output: WDC_Analysis/results/Airline/
        └─ Airline.csv

6️⃣  FUSION CENTRALISÉE
    merge_nested_types.py
    
    Parcourir tous les résultats PRIMARY:
    ├─ Airport/Airline_nested.csv
    ├─ Hotel/Airline_nested.csv
    ├─ Restaurant/Airline_nested.csv
    └─ ...
    
    Fusionner + dédupliquer → ONE global file:
    └─ Output: WDC_Analysis/results/ALL_TYPES/
        ├─ Airline_global.csv  (consolidé)
        ├─ Organization_global.csv
        ├─ Person_global.csv
        └─ manifest.json


📁 STRUCTURE FINALE:

WDC_Analysis/
├── data/
│   ├── Airport/
│   │   ├── Airport_lookup.csv
│   │   ├── Airport_01_quads.nq.gz
│   │   └── ...
│   ├── Hotel/
│   ├── Airline/
│   ├── Organization/
│   └── ... (toutes les classes)
│
├── results/
│   ├── Airport/
│   │   ├── Airport_nested.csv       (entités Airport de Airport.csv)
│   │   ├── Airline_nested.csv       (entités Airline trouvées dans Airport)
│   │   ├── Organization_nested.csv
│   │   ├── Person_nested.csv
│   │   └── extraction_state.sqlite
│   │
│   ├── Hotel/
│   │   ├── Hotel_nested.csv
│   │   ├── Airline_nested.csv       (DIFFÉRENTES données!)
│   │   ├── Organization_nested.csv
│   │   └── ...
│   │
│   ├── Restaurant/
│   │   └── ...
│   │
│   ├── ALL_TYPES/  ← INDEX CENTRALISÉ
│   │   ├── Airline_global.csv      (Airport.Airline + Hotel.Airline + ...)
│   │   ├── Organization_global.csv
│   │   ├── Person_global.csv
│   │   ├── manifest.json
│   │   └── SCHEMA (voir ci-dessous)
│   │
│   └── pipeline_report.json


⚙️  DÉDUPLICATION INTELLIGENTE:

Chaque entité est identifiée par son URI (subject):
├─ Même URI → même entité (supprimée)
└─ Propriétés fusionnées (complémenter données)

Exemple: Airline avec URI "http://example.com/airline/123"
├─ Trouvé dans Airport → URL, name, etc.
├─ Trouvé dans Hotel → address, phone, etc.
└─ CSV global → fusion des 2 + dédup


🔗 RELATIONS ENTRE FICHIERS:

Airport/Airline_nested.csv
    └─ subject: http://example.com/airline/123
       ├─ name: "Air France"
       ├─ iataCode: "AF"
       └─ foundIn: Airport_WDC

Hotel/Airline_nested.csv
    └─ subject: http://example.com/airline/123  ← MÊME
       ├─ name: "Air France"
       ├─ url: "https://airfrance.com"
       └─ foundIn: Hotel_WDC

ALL_TYPES/Airline_global.csv
    └─ subject: http://example.com/airline/123  ← DÉDUPLIQUÉ
       ├─ name: "Air France"
       ├─ iataCode: "AF"
       ├─ url: "https://airfrance.com"
       ├─ sources: ["Airport_WDC", "Hotel_WDC"]  ← TRAÇABILITÉ
       └─ property_count: 5


📊 SCHEMA des CSVs GLOBAUX:

Columns:
├─ subject          (URI unique de l'entité)
├─ property_*       (toutes les propriétés trouvées)
├─ sources          (liste des classes où trouvée)
├─ source_count     (combien de classes)
└─ merged_at        (timestamp de la fusion)


✨ BÉNÉFICES:

1. Complétude: Capture TOUS les types, même ceux imbriqués
2. Déduplication: Pas de doublon même si trouvé 10x
3. Traçabilité: Sait où vient chaque donnée
4. Extensibilité: Nouveau type trouvé → auto-ajouté à global
5. Performance: Fusion en Python/Pandas (parallélisable)
"""

print(__doc__)
