"""Synthetic-rot and model-collapse detection engine."""

from collapseradar.detectors.compressibility import (
    CompressibilityAccumulator,
    detect_compressibility,
)
from collapseradar.detectors.near_dupes import NearDupesAccumulator, detect_near_dupes
from collapseradar.detectors.pipeline import analyze_snapshot
from collapseradar.detectors.semantic_spread import (
    SemanticSpreadAccumulator,
    detect_semantic_spread,
)
from collapseradar.detectors.tail_loss import TailLossAccumulator, detect_tail_loss

__all__ = [
    "CompressibilityAccumulator",
    "NearDupesAccumulator",
    "SemanticSpreadAccumulator",
    "TailLossAccumulator",
    "analyze_snapshot",
    "detect_compressibility",
    "detect_near_dupes",
    "detect_semantic_spread",
    "detect_tail_loss",
]
