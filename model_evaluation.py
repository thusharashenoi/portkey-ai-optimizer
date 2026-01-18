#!/usr/bin/env python3
"""
Model Evaluation Script - Per Record Analysis
Analyzes Portkey export data and evaluates EACH record against the 4-pillar framework:

┌───────────────┬───────────────┬───────────────┬─────────────────┐
│     COST      │  PERFORMANCE  │    QUALITY    │   GOVERNANCE    │
├───────────────┼───────────────┼───────────────┼─────────────────┤
│ • Cost        │ • Latency     │ • Accuracy    │ • Content       │
│               │ • Context     │ • Consistency │   Filtering     │
│               │   Window      │ • Relevance   │ • Data Privacy  │
│               │ • Uptime/     │ • Code Gen    │ • Compliance    │
│               │   Reliability │   Quality     │ • Risk Level    │
│               │ • Traffic     │               │                 │
│               │   Weight      │               │                 │
└───────────────┴───────────────┴───────────────┴─────────────────┘

Usage: python model_evaluation.py [input_file.json] [output_file.json]
Default: python model_evaluation.py (uses export_data_20260117_165518.json)
"""

import json
import statistics
import sys
import re
from datetime import datetime
from collections import defaultdict
from pathlib import Path
from typing import Optional, Any

# Configuration
DEFAULT_INPUT_FILE = "export_data.json"
DEFAULT_OUTPUT_FILE = "historical_prompts.json"

# Model context window limits
MODEL_CONTEXT_LIMITS = {
    "claude-sonnet-4-20250514": 200000,
    "claude-3-5-sonnet-20241022": 200000,
    "claude-3-opus-20240229": 200000,
    "gpt-4": 8192,
    "gpt-4-turbo": 128000,
    "gpt-4o": 128000,
    "gpt-3.5-turbo": 16385,
    "llama-3.3-70b-versatile": 128000,
    "qwen3-32b": 32768,
    "gemini-pro": 32768,
    "gemini-1.5-pro": 1000000,
    "writer.palmyra-x5-v1:0": 128000,
}

DEFAULT_CONTEXT_LIMIT = 32768

# Provider compliance & privacy ratings (0-10 scale, based on public info)
PROVIDER_GOVERNANCE = {
    "anthropic": {
        "data_privacy_score": 9,
        "compliance": ["SOC2", "GDPR"],
        "content_filtering": True,
        "enterprise_ready": True,
    },
    "openai": {
        "data_privacy_score": 8,
        "compliance": ["SOC2", "GDPR", "HIPAA"],
        "content_filtering": True,
        "enterprise_ready": True,
    },
    "vertex-ai": {
        "data_privacy_score": 9,
        "compliance": ["SOC2", "GDPR", "HIPAA", "FedRAMP"],
        "content_filtering": True,
        "enterprise_ready": True,
    },
    "bedrock": {
        "data_privacy_score": 9,
        "compliance": ["SOC2", "GDPR", "HIPAA", "FedRAMP"],
        "content_filtering": True,
        "enterprise_ready": True,
    },
    "groq": {
        "data_privacy_score": 7,
        "compliance": ["SOC2"],
        "content_filtering": False,
        "enterprise_ready": False,
    },
}

# Cost benchmarks per provider (approximate $/1M tokens - combined input+output average)
PROVIDER_COST_BENCHMARKS = {
    "anthropic": 6.0,  # Claude Sonnet 4 average
    "openai": 5.0,
    "vertex-ai": 2.0,
    "bedrock": 3.0,
    "groq": 0.27,  # Very cheap due to inference optimization
}

# Latency benchmarks (ms for typical response)
LATENCY_BENCHMARKS = {
    "fast": 500,      # <500ms is excellent
    "moderate": 2000, # <2000ms is acceptable
    "slow": 5000,     # <5000ms is slow
    # >5000ms is very slow
}


def load_data(filepath: str) -> list:
    """Load the Portkey export JSON file."""
    with open(filepath, 'r') as f:
        return json.load(f)


def get_model_context_limit(model_name: str) -> int:
    """Get the context window limit for a model."""
    if not model_name:
        return DEFAULT_CONTEXT_LIMIT
    for key, limit in MODEL_CONTEXT_LIMITS.items():
        if key.lower() in model_name.lower():
            return limit
    return DEFAULT_CONTEXT_LIMIT


def calculate_percentile(data: list, percentile: float) -> float:
    """Calculate percentile value from a list of numbers."""
    if not data:
        return 0
    sorted_data = sorted(data)
    index = (len(sorted_data) - 1) * percentile / 100
    lower = int(index)
    upper = lower + 1
    if upper >= len(sorted_data):
        return sorted_data[lower]
    weight = index - lower
    return sorted_data[lower] * (1 - weight) + sorted_data[upper] * weight


def get_error_category(error: dict) -> str:
    """Categorize error type for risk assessment."""
    if not error:
        return None
    
    error_type = error.get("type", "")
    error_code = error.get("code", "")
    error_msg = error.get("message", "").lower()
    
    if "api key" in error_msg or "auth" in error_msg or error_code == "invalid_api_key":
        return "authentication_error"
    elif "not found" in error_msg or error_type == "NOT_FOUND" or error_code == "404":
        return "model_not_found"
    elif "rate limit" in error_msg:
        return "rate_limit"
    elif "timeout" in error_msg:
        return "timeout"
    elif "field required" in error_msg or "validation" in error_msg:
        return "validation_error"
    elif "content" in error_msg and "filter" in error_msg:
        return "content_filtered"
    else:
        return "unknown_error"


def calculate_risk_level(record: dict) -> dict:
    """Calculate risk level based on multiple factors."""
    risk_factors = []
    risk_score = 0  # 0-10 scale, 0 = no risk, 10 = critical risk
    
    status_code = record.get("response_status_code", 0)
    response = record.get("response", {})
    error = response.get("error")
    provider = record.get("ai_org", "unknown")
    
    # Success/Failure risk
    if status_code == 200:
        risk_score += 0
    elif status_code == 401:
        risk_score += 8
        risk_factors.append("Authentication failure - API key issue")
    elif status_code == 403:
        risk_score += 7
        risk_factors.append("Authorization failure - access denied")
    elif status_code == 404:
        risk_score += 5
        risk_factors.append("Resource not found - model/endpoint unavailable")
    elif status_code == 429:
        risk_score += 6
        risk_factors.append("Rate limited - capacity issues")
    elif status_code >= 500:
        risk_score += 7
        risk_factors.append("Server error - provider instability")
    elif status_code >= 400:
        risk_score += 4
        risk_factors.append(f"Client error ({status_code})")
    
    # Error message analysis
    if error:
        error_category = get_error_category(error)
        if error_category == "authentication_error":
            risk_factors.append("Credential exposure risk")
        elif error_category == "content_filtered":
            risk_score += 2
            risk_factors.append("Content policy violation detected")
    
    # Provider governance check
    provider_gov = PROVIDER_GOVERNANCE.get(provider, {})
    if not provider_gov.get("enterprise_ready", False):
        risk_score += 1
        risk_factors.append("Provider not enterprise-certified")
    
    # Normalize score
    risk_score = min(10, risk_score)
    
    return {
        "score": risk_score,
        "level": "critical" if risk_score >= 8 else "high" if risk_score >= 6 else "medium" if risk_score >= 4 else "low" if risk_score >= 2 else "none",
        "factors": risk_factors
    }


def evaluate_single_record(record: dict, global_stats: dict = None) -> dict:
    """
    Evaluate a single Portkey log record across all 4 pillars.
    Returns a comprehensive evaluation object.
    """
    # Extract basic info
    record_id = record.get("id", "unknown")
    trace_id = record.get("trace_id", "unknown")
    created_at = record.get("created_at", "")
    model = record.get("ai_model", "unknown")
    provider = record.get("ai_org", "unknown")
    status_code = record.get("response_status_code", 0)
    response_time = record.get("response_time", 0)
    
    # Token data
    req_tokens = record.get("req_units", 0) or record.get("normalized_req_tokens", 0)
    res_tokens = record.get("res_units", 0) or record.get("normalized_res_tokens", 0)
    total_tokens = record.get("total_units", 0) or record.get("normalized_total_tokens", 0)
    
    # Cost data
    cost = record.get("cost", 0)
    cost_currency = record.get("cost_currency", "USD")
    
    # Response analysis
    response = record.get("response", {})
    error = response.get("error")
    is_successful = status_code == 200 and not error
    
    # Context window
    context_limit = get_model_context_limit(model)
    context_utilization = (total_tokens / context_limit * 100) if context_limit > 0 else 0
    
    # Provider governance info
    provider_gov = PROVIDER_GOVERNANCE.get(provider, {
        "data_privacy_score": 5,
        "compliance": [],
        "content_filtering": None,
        "enterprise_ready": False,
    })
    
    # Calculate quality metrics (where possible)
    response_content = ""
    if is_successful:
        choices = response.get("choices", [])
        if choices:
            message = choices[0].get("message", {})
            response_content = message.get("content", "")
    
    # ============================================
    # PILLAR 1: COST
    # ============================================
    cost_per_1k_tokens = (cost / total_tokens * 1000) if total_tokens > 0 else None
    cost_benchmark = PROVIDER_COST_BENCHMARKS.get(provider)
    cost_efficiency = None
    if cost_per_1k_tokens and cost_benchmark:
        # Ratio: <1 means better than benchmark, >1 means worse
        cost_efficiency = cost_per_1k_tokens / cost_benchmark
    
    cost_evaluation = {
        "cost_usd": cost,
        "cost_currency": cost_currency,
        "request_tokens": req_tokens,
        "response_tokens": res_tokens,
        "total_tokens": total_tokens,
        "cost_per_1k_tokens_usd": round(cost_per_1k_tokens, 6) if cost_per_1k_tokens else None,
        "cost_efficiency_vs_benchmark": round(cost_efficiency, 3) if cost_efficiency else None,
        "cost_efficiency_note": "< 1.0 = better than typical, > 1.0 = more expensive than typical" if cost_efficiency else "N/A - no cost data or benchmark",
        "normalized_tokens": {
            "request": record.get("normalized_req_tokens", 0),
            "response": record.get("normalized_res_tokens", 0),
            "total": record.get("normalized_total_tokens", 0),
            "method": record.get("normalization_method", "unknown")
        }
    }
    
    # ============================================
    # PILLAR 2: PERFORMANCE
    # ============================================
    # Latency classification
    if response_time <= LATENCY_BENCHMARKS["fast"]:
        latency_ = "excellent"
    elif response_time <= LATENCY_BENCHMARKS["moderate"]:
        latency_rating = "good"
    elif response_time <= LATENCY_BENCHMARKS["slow"]:
        latency_rating = "slow"
    else:
        latency_rating = "very_slow"
    
    # Tokens per second (throughput) - only for successful responses
    tokens_per_second = None
    if is_successful and response_time > 0 and res_tokens > 0:
        tokens_per_second = round(res_tokens / (response_time / 1000), 2)
    
    # Traffic weight (relative to global stats if available)
    traffic_weight = None
    if global_stats and global_stats.get("total_requests", 0) > 0:
        model_requests = global_stats.get("model_counts", {}).get(model, 0)
        traffic_weight = round(model_requests / global_stats["total_requests"] * 100, 2)
    
    performance_evaluation = {
        "latency": {
            "response_time_ms": response_time,
            "rating": latency_rating,
            "tokens_per_second": tokens_per_second,
        },
        "context_window": {
            "model_limit": context_limit,
            "tokens_used": total_tokens,
            "utilization_percent": round(context_utilization, 4),
        },
        "reliability": {
            "status_code": status_code,
            "is_successful": is_successful,
            "retry_attempts": int(record.get("request_details", {}).get("headers", {}).get("x-stainless-retry-count", 0)),
            "cache_status": record.get("response_details", {}).get("headers", {}).get("x-portkey-cache-status", "unknown"),
        },
        "traffic_weight": {
            "model": model,
            "model_traffic_share_percent": traffic_weight,
        }
    }
    
    # ============================================
    # PILLAR 3: QUALITY
    # ============================================
    # Quality metrics are limited without ground truth
    response_length = len(response_content) if response_content else 0
    
    quality_evaluation = {
        "accuracy": {
            "note": "Requires ground truth or human evaluation for precise measurement",
            "has_response": is_successful and bool(response_content),
            "response_length_chars": response_length,
            "finish_reason": response.get("choices", [{}])[0].get("finish_reason") if response.get("choices") else None,
        },
        "consistency": {
            "note": "Requires multiple runs with same prompt for variance analysis",
            "placeholder_score": None,
        },
        "relevance": {
            "note": "Requires LLM-as-judge or semantic similarity analysis",
            "placeholder_score": None,
        },
        "code_gen_quality": {
            "note": "Requires code execution tests and syntax validation",
            "detected_code_in_response": bool(response_content and ("```" in response_content or "def " in response_content or "function " in response_content)),
            "placeholder_score": None,
        }
    }
    
    # ============================================
    # PILLAR 4: GOVERNANCE
    # ============================================
    risk_assessment = calculate_risk_level(record)
    
    governance_evaluation = {
        "content_filtering": {
            "provider_has_filtering": provider_gov.get("content_filtering"),
            "was_filtered": error and get_error_category(error) == "content_filtered",
        },
        "data_privacy": {
            "provider": provider,
            "privacy_score": provider_gov.get("data_privacy_score"),
            "privacy_score_note": "Score out of 10 based on provider policies",
        },
        "compliance": {
            "provider_certifications": provider_gov.get("compliance", []),
            "enterprise_ready": provider_gov.get("enterprise_ready", False),
        },
        "risk_level": risk_assessment,
    }
    
    # ============================================
    # ERROR ANALYSIS (if applicable)
    # ============================================
    error_analysis = None
    if error:
        error_analysis = {
            "error_occurred": True,
            "error_type": error.get("type"),
            "error_code": error.get("code"),
            "error_message": error.get("message"),
            "error_category": get_error_category(error),
            "provider_reported": response.get("provider"),
        }
    
    # ============================================
    # CONSTRUCT FINAL EVALUATION
    # ============================================
    evaluation = {
        "record_id": record_id,
        "trace_id": trace_id,
        "created_at": created_at,
        "model": model,
        "provider": provider,
        "request_summary": {
            "full_prompt": record.get("request", {}).get("messages", [{}])[-1].get("content", "") if record.get("request", {}).get("messages") else None,
            "prompt_preview": (record.get("request", {}).get("messages", [{}])[-1].get("content", "")[:100] + "...") if record.get("request", {}).get("messages") and len(record.get("request", {}).get("messages", [{}])[-1].get("content", "")) > 100 else record.get("request", {}).get("messages", [{}])[-1].get("content", "") if record.get("request", {}).get("messages") else None,
            "max_tokens_requested": record.get("request", {}).get("max_tokens") or record.get("request", {}).get("MAX_TOKENS"),
        },
        "evaluation": {
            "cost": cost_evaluation,
            "performance": performance_evaluation,
            "quality": quality_evaluation,
            "governance": governance_evaluation,
        },
        "error_analysis": error_analysis,
        "overall_status": "success" if is_successful else "failed",
    }
    
    return evaluation


def calculate_global_stats(logs: list) -> dict:
    """Calculate global statistics for context in per-record evaluation."""
    if not logs:
        return {}
    
    model_counts = defaultdict(int)
    provider_counts = defaultdict(int)
    all_latencies = []
    all_costs = []
    successful_count = 0
    
    for log in logs:
        model = log.get("ai_model", "unknown")
        provider = log.get("ai_org", "unknown")
        model_counts[model] += 1
        provider_counts[provider] += 1
        all_latencies.append(log.get("response_time", 0))
        all_costs.append(log.get("cost", 0))
        if log.get("response_status_code") == 200:
            successful_count += 1
    
    return {
        "total_requests": len(logs),
        "successful_requests": successful_count,
        "success_rate": round(successful_count / len(logs) * 100, 2) if logs else 0,
        "model_counts": dict(model_counts),
        "provider_counts": dict(provider_counts),
        "latency_stats": {
            "mean_ms": round(statistics.mean(all_latencies), 2) if all_latencies else 0,
            "median_ms": round(statistics.median(all_latencies), 2) if all_latencies else 0,
            "p95_ms": round(calculate_percentile(all_latencies, 95), 2),
            "p99_ms": round(calculate_percentile(all_latencies, 99), 2),
        },
        "cost_stats": {
            "total_usd": round(sum(all_costs), 6),
            "mean_usd": round(statistics.mean(all_costs), 6) if all_costs else 0,
        }
    }


def evaluate_all_records(logs: list) -> dict:
    """
    Evaluate all records in the export data.
    Returns both per-record evaluations and aggregate summaries.
    """
    # Calculate global stats first for context
    global_stats = calculate_global_stats(logs)
    
    # Evaluate each record
    per_record_evaluations = []
    for log in logs:
        evaluation = evaluate_single_record(log, global_stats)
        per_record_evaluations.append(evaluation)
    
    # Aggregate by model
    model_summaries = defaultdict(lambda: {
        "count": 0,
        "successful": 0,
        "total_cost": 0,
        "total_tokens": 0,
        "latencies": [],
    })
    
    for log in logs:
        model = log.get("ai_model", "unknown")
        model_summaries[model]["count"] += 1
        if log.get("response_status_code") == 200:
            model_summaries[model]["successful"] += 1
        model_summaries[model]["total_cost"] += log.get("cost", 0)
        model_summaries[model]["total_tokens"] += log.get("total_units", 0) or log.get("normalized_total_tokens", 0)
        model_summaries[model]["latencies"].append(log.get("response_time", 0))
    
    # Finalize model summaries
    for model, data in model_summaries.items():
        data["success_rate_percent"] = round(data["successful"] / data["count"] * 100, 2) if data["count"] > 0 else 0
        data["avg_latency_ms"] = round(statistics.mean(data["latencies"]), 2) if data["latencies"] else 0
        data["cost_per_1k_tokens"] = round((data["total_cost"] / data["total_tokens"] * 1000), 6) if data["total_tokens"] > 0 else None
        del data["latencies"]  # Remove raw data from output
    
    # Construct final output
    results = {
        "metadata": {
            "evaluation_timestamp": datetime.now().isoformat(),
            "input_file": sys.argv[1] if len(sys.argv) > 1 else DEFAULT_INPUT_FILE,
            "total_records_evaluated": len(logs),
            "evaluation_framework": {
                "pillars": ["COST", "PERFORMANCE", "QUALITY", "GOVERNANCE"],
                "cost_metrics": ["Cost", "Cost per 1K tokens", "Token usage"],
                "performance_metrics": ["Latency", "Context Window", "Uptime/Reliability", "Traffic Weight"],
                "quality_metrics": ["Accuracy (placeholder)", "Consistency (placeholder)", "Relevance (placeholder)", "Code Gen Quality (placeholder)"],
                "governance_metrics": ["Content Filtering", "Data Privacy", "Compliance", "Risk Level"],
            }
        },
        "global_statistics": global_stats,
        "model_summaries": dict(model_summaries),
        "per_record_evaluations": per_record_evaluations,
    }
    
    return results


def main():
    """Main execution function."""
    # Parse command line arguments
    input_file = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_INPUT_FILE
    output_file = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_OUTPUT_FILE
    
    print(f"=" * 70)
    print("PORTKEY MODEL EVALUATION - Per Record Analysis")
    print(f"=" * 70)
    print(f"\nLoading data from: {input_file}")
    
    logs = load_data(input_file)
    print(f"Loaded {len(logs)} log records")
    
    print("\nEvaluating all records across 4 pillars:")
    print("  • COST: Cost, cost per token, efficiency benchmarks")
    print("  • PERFORMANCE: Latency, context window, reliability, traffic")
    print("  • QUALITY: Accuracy, consistency, relevance, code gen")
    print("  • GOVERNANCE: Content filtering, privacy, compliance, risk")
    print()
    
    results = evaluate_all_records(logs)
    
    print(f"Saving results to: {output_file}")
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2, default=str)
    
    # Print summary
    print(f"\n{'=' * 70}")
    print("EVALUATION COMPLETE")
    print(f"{'=' * 70}")
    print(f"\n📊 Records Evaluated: {results['metadata']['total_records_evaluated']}")
    print(f"✅ Success Rate: {results['global_statistics']['success_rate']}%")
    print(f"💰 Total Cost: ${results['global_statistics']['cost_stats']['total_usd']} USD")
    print(f"⚡ Mean Latency: {results['global_statistics']['latency_stats']['mean_ms']}ms")
    
    print(f"\n📈 Model Summary:")
    for model, summary in results['model_summaries'].items():
        status = "✅" if summary['success_rate_percent'] == 100 else "⚠️" if summary['success_rate_percent'] > 0 else "❌"
        print(f"  {status} {model}: {summary['count']} requests, {summary['success_rate_percent']}% success")
    
    print(f"\n📁 Full results saved to: {output_file}")


if __name__ == "__main__":
    main()
