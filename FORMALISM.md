"""
DÉFINITIONS FORMELLES - C-Sets et Métriques
============================================

C-SET (Concept Set) : représentation formelle d'un type T dans un dataset D

Ĉ(T, D) = {
    type: T ∈ Schema.org
    properties: P(T) = ensemble des propriétés du type T
    instances: I(T, D) = {instances de T dans D}
    coverage: CV(T, D) = |P(T)| / max_properties  (optionnel, mais utile)
    entity_count: |I(T, D)|
    property_count: |P(T)|
}

METRICS :
├─ Entity Count (|I(T, D)|)        : nombre d'instances du type dans D
├─ Property Count (|P(T)|)         : nombre de propriétés du type
├─ Property Density                : % de propriétés avec au moins 1 value
├─ Property Completeness           : moyenne des propriétés remplies par entité
└─ Coverage CV(T, D)               : structuredness du type dans D

COHERENCE :
CH(T, D) = Σ WT(CV(T, D)) × CV(T, D)
           ∀T ∈ T

où WT(CV(T, D)) = (|P(T)| + |I(T, D)|) / Σ(|P(T')| + |I(T', D)|))
                   ∀T' ∈ T

PIPELINE:
1. Load C-sets from extraction results
2. Compute metrics for each type
3. Compute coverage for each type
4. Compute weights WT(T)
5. Compute global coherence CH(T, D)
6. Generate report
"""
