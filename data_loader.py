"""
Data Loader for Hybrid Replay

Parses Portkey's 4D evaluation format and provides helper functions
for smart replay selection.
"""

import json
from typing import Dict, List, Tuple
from dataclasses import dataclass, field


@dataclass
class PortkeyRecord:
    """A parsed Portkey record."""
    record_id: str
    trace_id: str
    created_at: str
    model: str
    provider: str
    prompt_preview: str
    full_prompt: str
    cost_usd: float
    request_tokens: int
    response_tokens: int
    total_tokens: int
    cost_per_1k_tokens: float
    latency_ms: int
    latency_rating: str
    tokens_per_second: float
    privacy_score: int
    risk_level: str
    is_successful: bool
    finish_reason: str
    original_response: str = ""


@dataclass 
class OptimizationCandidate:
    """A record that needs optimization via replay."""
    record_id: str
    prompt_preview: str
    full_prompt: str
    original_model: str
    original_provider: str
    original_cost_usd: float
    original_latency_ms: int
    latency_rating: str
    privacy_score: int
    risk_level: str
    original_response: str = ""
    optimization_reasons: List[str] = field(default_factory=list)


def load_portkey_data(filepath: str) -> Dict:
    """Load historical prompts in Portkey 4D evaluation format."""
    with open(filepath) as f:
        return json.load(f)


def parse_portkey_records(data: Dict) -> List[PortkeyRecord]:
    """Parse Portkey 4D evaluation format into structured records."""
    records = []
    
    evaluations = data.get("per_record_evaluations", [])
    
    for eval_record in evaluations:
        evaluation = eval_record.get("evaluation", {})
        cost_data = evaluation.get("cost", {})
        perf_data = evaluation.get("performance", {})
        gov_data = evaluation.get("governance", {})
        quality_data = evaluation.get("quality", {})
        
        # Extract prompt text - prioritize full_prompt over prompt_preview
        request_summary = eval_record.get("request_summary", {})
        full_prompt = request_summary.get("full_prompt", "")
        prompt_preview = full_prompt[:100] + "..." if len(full_prompt) > 100 else full_prompt
        
        records.append(PortkeyRecord(
            record_id=eval_record.get("record_id", ""),
            trace_id=eval_record.get("trace_id", ""),
            created_at=eval_record.get("created_at", ""),
            model=eval_record.get("model", ""),
            provider=eval_record.get("provider", ""),
            prompt_preview=prompt_preview,
            full_prompt=full_prompt,
            cost_usd=cost_data.get("cost_usd", 0),
            request_tokens=cost_data.get("request_tokens", 0),
            response_tokens=cost_data.get("response_tokens", 0),
            total_tokens=cost_data.get("total_tokens", 0),
            cost_per_1k_tokens=cost_data.get("cost_per_1k_tokens_usd", 0),
            latency_ms=perf_data.get("latency", {}).get("response_time_ms", 0),
            latency_rating=perf_data.get("latency", {}).get("rating", "unknown"),
            tokens_per_second=perf_data.get("latency", {}).get("tokens_per_second", 0),
            privacy_score=gov_data.get("data_privacy", {}).get("privacy_score", 5),
            risk_level=gov_data.get("risk_level", {}).get("level", "none"),
            is_successful=perf_data.get("reliability", {}).get("is_successful", False),
            finish_reason=quality_data.get("accuracy", {}).get("finish_reason", "unknown"),
            original_response=request_summary.get("original_response", "")
        ))
    
    return records


def needs_optimization(record: PortkeyRecord) -> Tuple[bool, List[str]]:
    """
    Determine if a record needs optimization via replay.
    
    Optimization triggers:
    - Cost per 1k tokens > $0.10 (expensive)
    - Latency rating = slow or very_slow
    - Privacy score < 7
    - Finish reason = length (truncated)
    """
    reasons = []
    
    # Cost check
    if record.cost_per_1k_tokens > 0.10:
        reasons.append(f"High cost: ${record.cost_per_1k_tokens:.3f}/1K tokens")
    
    # Latency check
    if record.latency_rating in ["slow", "very_slow"]:
        reasons.append(f"Latency: {record.latency_rating} ({record.latency_ms}ms)")
    
    # Governance check  
    if record.privacy_score < 7:
        reasons.append(f"Low privacy score: {record.privacy_score}/10")
    
    if record.risk_level not in ["none", "low"]:
        reasons.append(f"Governance risk: {record.risk_level}")
    
    # Quality check - truncated responses
    if record.finish_reason == "length":
        reasons.append("Response truncated (hit max tokens)")
    
    return len(reasons) > 0, reasons


def get_optimization_candidates(records: List[PortkeyRecord]) -> List[OptimizationCandidate]:
    """
    Filter records to get only those needing optimization.
    This is the HYBRID approach - don't replay everything.
    """
    candidates = []
    
    for record in records:
        needs_opt, reasons = needs_optimization(record)
        
        if not needs_opt:
            continue
        
        candidates.append(OptimizationCandidate(
            record_id=record.record_id,
            prompt_preview=record.prompt_preview,
            full_prompt=record.full_prompt,
            original_model=record.model,
            original_provider=record.provider,
            original_cost_usd=record.cost_usd,
            original_latency_ms=record.latency_ms,
            latency_rating=record.latency_rating,
            privacy_score=record.privacy_score,
            risk_level=record.risk_level,
            original_response=record.original_response,
            optimization_reasons=reasons
        ))
    
    return candidates


def get_global_stats(data: Dict) -> Dict:
    """Extract global statistics from Portkey data."""
    return data.get("global_statistics", {})


def get_model_summaries(data: Dict) -> Dict:
    """Extract model summaries from Portkey data."""
    return data.get("model_summaries", {})


def get_replay_summary(data: Dict) -> Dict:
    """Get comprehensive summary of replay decisions."""
    records = parse_portkey_records(data)
    candidates = get_optimization_candidates(records)
    
    optimal_records = [r for r in records if not needs_optimization(r)[0]]
    
    return {
        "total_records": len(records),
        "to_replay": len(candidates),
        "to_skip": len(optimal_records),
        "replay_rate": f"{(len(candidates) / len(records) * 100):.1f}%" if records else "0%",
        "skipped_details": [
            {"record_id": r.record_id, "model": r.model, "reason": "Already optimal"}
            for r in optimal_records
        ],
        "replay_reasons": {c.record_id: c.optimization_reasons for c in candidates},
        "global_stats": get_global_stats(data),
        "model_summaries": get_model_summaries(data)
    }
