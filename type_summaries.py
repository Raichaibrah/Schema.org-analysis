"""
Résumés statistiques des types et de leurs propriétés.
"""

from dataclasses import dataclass, field
from typing import Dict, Set
import pandas as pd


@dataclass
class TypeSummary:
    """Résumé d'un type et de ses propriétés dans un jeu de données."""

    type_name: str                           
    type_uri: str                            
    properties: Set[str] = field(default_factory=set) 
    entity_count: int = 0                    
    property_count: int = 0                  
    entity_property_pairs: int = 0           
    property_density: Dict[str, float] = field(default_factory=dict)

    property_completeness: float = 0.0       
    coverage: float = 0.0                    
    weight: float = 0.0                      

    source_classes: Set[str] = field(default_factory=set)
    dataset: str = ""

    def compute_metrics(self):
        """Calcule les métriques du type."""
        if self.entity_count == 0:
            return

        if self.entity_property_pairs > 0:
            self.property_completeness = self.entity_property_pairs / self.entity_count
        else:
            self.property_completeness = 0.0

        max_properties = self.property_count if self.property_count > 0 else 1
        self.coverage = min(1.0, self.property_completeness / max_properties)

    def to_dict(self) -> dict:
        """Exporte en dictionnaire"""
        return {
            "type": self.type_name,
            "type_uri": self.type_uri,
            "entity_count": self.entity_count,
            "property_count": self.property_count,
            "properties": sorted(list(self.properties)),
            "property_completeness": round(self.property_completeness, 3),
            "coverage": round(self.coverage, 3),
            "weight": round(self.weight, 3),
            "sources": sorted(list(self.source_classes))
        }

    def __str__(self):
        return (
            f"C({self.type_name}, {self.dataset})\n"
            f"  Entities: {self.entity_count:,}\n"
            f"  Properties: {self.property_count}\n"
            f"  Completeness: {self.property_completeness:.2f}\n"
            f"  Coverage: {self.coverage:.3f}\n"
            f"  Weight: {self.weight:.3f}"
        )


class TypeSummaryCollection:
    """Collection de résumés par type pour un jeu de données."""

    def __init__(self, dataset_name: str):
        self.dataset_name = dataset_name
        self.type_summaries: Dict[str, TypeSummary] = {}

    def add_type_summary(self, type_summary: TypeSummary):
        """Ajoute un résumé de type à la collection."""
        type_summary.dataset = self.dataset_name
        self.type_summaries[type_summary.type_name] = type_summary

    def compute_weights(self):
        """Calcule les poids WT(T) pour la cohérence"""
        total_sum = sum(
            c.property_count + c.entity_count
            for c in self.type_summaries.values()
        )

        if total_sum == 0:
            return

        for type_summary in self.type_summaries.values():
            type_summary.weight = (type_summary.property_count + type_summary.entity_count) / total_sum

    def compute_coherence(self) -> float:
        """Calcule la cohérence globale CH(T, D) = Σ WT(T) × CV(T, D)"""
        if not self.type_summaries:
            return 0.0

        total_coherence = sum(
            c.weight * c.coverage
            for c in self.type_summaries.values()
        )

        return total_coherence

    def to_dataframe(self) -> pd.DataFrame:
        """Exporte la collection en DataFrame"""
        rows = [c.to_dict() for c in self.type_summaries.values()]
        df = pd.DataFrame(rows)
        return df.sort_values("entity_count", ascending=False)

    def summary(self) -> dict:
        """Résumé statistique de la collection"""
        if not self.type_summaries:
            return {}

        entity_counts = [c.entity_count for c in self.type_summaries.values()]
        property_counts = [c.property_count for c in self.type_summaries.values()]
        coverages = [c.coverage for c in self.type_summaries.values()]

        return {
            "dataset": self.dataset_name,
            "type_count": len(self.type_summaries),
            "total_entities": sum(entity_counts),
            "avg_entities_per_type": sum(entity_counts) / len(self.type_summaries) if self.type_summaries else 0,
            "avg_properties_per_type": sum(property_counts) / len(self.type_summaries) if self.type_summaries else 0,
            "avg_coverage": sum(coverages) / len(self.type_summaries) if self.type_summaries else 0,
            "coherence": self.compute_coherence(),
            "types": {c.type_name: c.to_dict() for c in self.type_summaries.values()}
        }

    def __str__(self):
        summary = self.summary()
        return (
            f"TypeSummaryCollection: {self.dataset_name}\n"
            f"  Types: {summary.get('type_count', 0)}\n"
            f"  Total Entities: {summary.get('total_entities', 0):,}\n"
            f"  Avg Entities/Type: {summary.get('avg_entities_per_type', 0):.0f}\n"
            f"  Avg Properties/Type: {summary.get('avg_properties_per_type', 0):.1f}\n"
            f"  Avg Coverage: {summary.get('avg_coverage', 0):.3f}\n"
            f"  Coherence: {summary.get('coherence', 0):.3f}"
        )
