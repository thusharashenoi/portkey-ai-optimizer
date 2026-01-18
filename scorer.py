"""
Multi-Dimensional Scorer

Computes weighted composite scores across Cost, Performance, Quality, and Governance.
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class MultiDimensionalScore:
    """4D evaluation score."""
    cost_score: float
    performance_score: float
    quality_score: float
    governance_score: float
    overall_score: float


def compute_multi_dimensional_score(
    tokens_in: int,
    tokens_out: int,
    latency_ms: int,
    quality_score: float,
    governance_score: float,
    cost_usd: Optional[float] = None,
    weights: Optional[dict] = None
) -> MultiDimensionalScore:
    """
    Compute a weighted 4-dimensional score.
    
    Args:
        tokens_in: Input tokens
        tokens_out: Output tokens
        latency_ms: Response latency in milliseconds
        quality_score: Quality score (0-1)
        governance_score: Governance score (0-1)
        cost_usd: Cost in USD (optional)
        weights: Custom weights for dimensions
    
    Returns:
        MultiDimensionalScore with all dimension scores
    """
    # Default weights
    if weights is None:
        weights = {
            "cost": 0.25,
            "performance": 0.20,
            "quality": 0.35,
            "governance": 0.20
        }
    
    # Cost score (lower cost = higher score)
    total_tokens = (tokens_in or 0) + (tokens_out or 0)
    if cost_usd and total_tokens > 0:
        cost_per_1k = (cost_usd / total_tokens) * 1000
        cost_score = min(1.0, 0.01 / max(cost_per_1k, 0.001))
    else:
        cost_score = 0.5
    
    # Performance score (lower latency = higher score)
    if latency_ms and latency_ms > 0:
        if latency_ms <= 1000:
            perf_score = 1.0
        elif latency_ms >= 5000:
            perf_score = 0.2
        else:
            perf_score = 1.0 - 0.8 * ((latency_ms - 1000) / 4000)
    else:
        perf_score = 0.5
    
    # Weighted overall
    overall = (
        weights["cost"] * cost_score +
        weights["performance"] * perf_score +
        weights["quality"] * quality_score +
        weights["governance"] * governance_score
    )
    
    return MultiDimensionalScore(
        cost_score=round(cost_score, 3),
        performance_score=round(perf_score, 3),
        quality_score=round(quality_score, 3),
        governance_score=round(governance_score, 3),
        overall_score=round(overall, 3)
    )
