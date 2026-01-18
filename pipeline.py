#!/usr/bin/env python3
"""
Unified Pipeline for Portkey LLM Optimization

Complete pipeline that:
1. Fetches logs from Portkey (exportRetrival)
2. Transforms with 4D evaluation (model_evaluation)
3. Runs hybrid replay for optimization candidates
4. Generates dashboard insights

Usage:
    python pipeline.py <username> [--from-date DATE] [--to-date DATE]
    python pipeline.py <username> --skip-fetch --skip-eval  # Only replay
    python pipeline.py --input historical_prompts.json      # From existing file
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

from dotenv import load_dotenv

# Load environment
load_dotenv()


def run_step(description: str, command: list, check: bool = True) -> bool:
    """Run a pipeline step with logging."""
    print(f"\n{'='*60}")
    print(f"📌 {description}")
    print(f"{'='*60}")
    
    try:
        result = subprocess.run(command, check=check, capture_output=False)
        return result.returncode == 0
    except subprocess.CalledProcessError as e:
        print(f"❌ Step failed with exit code {e.returncode}")
        return False


def run_hybrid_replay(input_file: str, output_file: str, candidate_models: list, max_models_per_prompt: int = 2):
    """Run hybrid replay on 4D evaluated data."""
    from data_loader import (
        load_portkey_data,
        parse_portkey_records,
        get_optimization_candidates,
        get_global_stats,
        get_model_summaries
    )
    from replay import replay_with_portkey
    from scorer import compute_multi_dimensional_score
    from insights import generate_dashboard_insights
    
    print(f"\n📚 Loading evaluated data from: {input_file}")
    data = load_portkey_data(input_file)
    records = parse_portkey_records(data)
    global_stats = get_global_stats(data)
    model_summaries = get_model_summaries(data)
    
    print(f"   Loaded {len(records)} records")
    print(f"   Original cost: ${global_stats.get('cost_stats', {}).get('total_usd', 0):.2f}")
    print(f"   Original latency: {global_stats.get('latency_stats', {}).get('mean_ms', 0):.0f}ms")
    
    # Get optimization candidates
    candidates = get_optimization_candidates(records)
    optimal = [r for r in records if r not in [c for c in candidates]]
    
    print(f"\n🔍 Optimization Analysis:")
    print(f"   Total records: {len(records)}")
    print(f"   Need optimization: {len(candidates)}")
    print(f"   Already optimal: {len(records) - len(candidates)}")
    
    if not candidates:
        print("   ✅ All records already optimal - no replay needed!")
        return
    
    print(f"\n   🎯 Top optimization reasons:")
    for c in candidates[:5]:
        reasons = ", ".join(c.optimization_reasons[:2])
        print(f"      - {c.record_id[:8]}...: {reasons}")
    
    # Run replay
    print(f"\n🚀 Running replay for {len(candidates)} candidates...")
    
    replay_results = []
    
    for i, candidate in enumerate(candidates):
        print(f"   [{i+1}/{len(candidates)}] {candidate.record_id[:8]}...")
        
        prompt_record = {
            "prompt_id": candidate.record_id,
            "user_prompt": candidate.full_prompt or candidate.prompt_preview,
            "system_prompt": "You are a helpful assistant."
        }
        
        # Use a rotating index to ensure all models are tested across the set of prompts
        # even if max_models_per_prompt is low.
        start_idx = i % len(candidate_models)
        
        models_tried = 0
        for offset in range(len(candidate_models)):
            model_idx = (start_idx + offset) % len(candidate_models)
            model_tuple = candidate_models[model_idx]
            model_name, provider = model_tuple
            
            # Skip if same as original
            if model_name == candidate.original_model:
                continue
            
            if models_tried >= max_models_per_prompt:
                break
            
            result = replay_with_portkey(
                prompt_record, 
                model_tuple, 
                original_response=candidate.original_response
            )
            
            # Add context
            result["original_model"] = candidate.original_model
            result["original_provider"] = candidate.original_provider
            result["original_cost_usd"] = candidate.original_cost_usd
            result["original_latency_ms"] = candidate.original_latency_ms
            result["optimization_reasons"] = candidate.optimization_reasons
            result["prompt_preview"] = candidate.prompt_preview
            
            # Score
            if not result.get("error"):
                # Calculated quality score and reasoning are already in 'result' from replay_with_portkey
                
                # Calculate latency improvement
                if result.get("latency_ms") and candidate.original_latency_ms:
                    improvement = ((candidate.original_latency_ms - result["latency_ms"]) / candidate.original_latency_ms) * 100
                    result["latency_improvement_percent"] = round(improvement, 1)
                
                # Compute 4D score using dynamic quality_score
                score = compute_multi_dimensional_score(
                    tokens_in=result.get("tokens_in") or 0,
                    tokens_out=result.get("tokens_out") or 0,
                    latency_ms=result.get("latency_ms") or 0,
                    quality_score=result["quality_score"], # Dynamic score
                    governance_score=result["governance_score"] if "governance_score" in result else 0.9 if provider in ["openai", "anthropic"] else 0.7,
                    cost_usd=result.get("cost")
                )
                result["overall_score"] = score.overall_score
                result["governance_score"] = score.governance_score # Ensure it's in result for insights.py
            else:
                result["quality_score"] = 0
                result["governance_score"] = 0
            
            replay_results.append(result)
            models_tried += 1
    
    print(f"\n   ✅ Completed {len(replay_results)} replay requests")
    
    # Save raw results
    with open("replay_results.json", "w") as f:
        json.dump(replay_results, f, indent=2)
    
    # Generate dashboard insights
    print("\n💡 Generating dashboard insights...")
    
    insights = generate_dashboard_insights(
        records=records,
        candidates=candidates,
        replay_results=replay_results,
        global_stats=global_stats,
        model_summaries=model_summaries
    )
    
    with open(output_file, "w") as f:
        json.dump(insights, f, indent=2)
    
    print(f"   ✅ Insights saved to: {output_file}")
    
    # Print summary
    print(f"\n{'='*60}")
    print("📊 PIPELINE SUMMARY")
    print(f"{'='*60}")
    
    if insights.get("alternative_model_performance"):
        print("\n📈 Model Comparison:")
        for m in insights["alternative_model_performance"]:
            print(f"   {m['model']}:")
            print(f"      - Latency: {m['avg_latency_ms']}ms ({m['avg_latency_improvement_percent']:+.0f}% vs original)")
            print(f"      - Quality: {m['avg_quality_score']:.1f}")
            print(f"      - Governance: {m['avg_governance_score']:.1f}")
    
    if insights.get("recommendations"):
        print("\n💡 RECOMMENDATIONS:")
        for rec in insights["recommendations"]:
            print(f"   [{rec['impact'].upper()}] {rec['recommendation']}")
    
    print(f"\n📁 Output files:")
    print(f"   - {output_file}")
    print(f"   - replay_results.json")


def main():
    parser = argparse.ArgumentParser(
        description="Unified Pipeline for Portkey LLM Optimization",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python pipeline.py thushara.shenoi                    # Full pipeline
  python pipeline.py thushara.shenoi --skip-fetch       # Skip log fetching
  python pipeline.py --input historical_prompts.json   # Replay only
        """
    )
    
    parser.add_argument("username", nargs="?", help="Username to filter logs by")
    parser.add_argument("--from-date", default="2026-01-01T00:00:00Z", help="Start date for log export")
    parser.add_argument("--to-date", default="2026-01-31T23:59:59Z", help="End date for log export")
    parser.add_argument("--skip-fetch", action="store_true", help="Skip log fetching step")
    parser.add_argument("--skip-eval", action="store_true", help="Skip evaluation step")
    parser.add_argument("--input", "-i", type=str, help="Input file for replay (skips fetch and eval)")
    parser.add_argument("--output", "-o", default="dashboard_insights.json", help="Output file for insights")
    parser.add_argument("--models", nargs="+", 
                        default=[
                            "gpt-4o:openai",
                            "gpt-4o-mini:openai",
                            "claude-3-5-sonnet-20240620:anthropic",
                            "claude-3-haiku-20240307:anthropic",
                            "gpt-3.5-turbo:openai"
                        ],
                        help="Alternative models to test (format: model:provider)")
    
    args = parser.parse_args()
    
    print(f"\n{'='*60}")
    print("🚀 PORTKEY LLM OPTIMIZATION PIPELINE")
    print(f"{'='*60}")
    print(f"   Time: {datetime.now().isoformat()}")
    
    # Parse models
    candidate_models = []
    for m in args.models:
        parts = m.split(":")
        if len(parts) == 2:
            candidate_models.append((parts[0], parts[1]))
        else:
            print(f"⚠️ Invalid model format: {m} (expected model:provider)")
    
    print(f"   Alternative models: {[m[0] for m in candidate_models]}")
    
    # Determine input file
    input_file = args.input or "historical_prompts.json"
    
    # Step 1: Fetch logs
    if not args.input and not args.skip_fetch:
        if not args.username:
            print("❌ Username required for log fetching")
            print("   Use: python pipeline.py <username>")
            print("   Or:  python pipeline.py --input <file>")
            sys.exit(1)
        
        print(f"\n📡 Step 1: Fetching logs for user: {args.username}")
        success = run_step(
            "Fetching Portkey logs",
            ["python3", "exportRetrival.py", args.username, "--from-date", args.from_date, "--to-date", args.to_date]
        )
        if not success:
            print("❌ Log fetching failed")
            sys.exit(1)
    else:
        print("\n⏭️ Step 1: Skipping log fetch")
    
    # Step 2: Evaluate with 4D framework
    if not args.input and not args.skip_eval:
        print("\n📊 Step 2: Running 4D evaluation")
        success = run_step(
            "4D Model Evaluation",
            ["python3", "model_evaluation.py", "export_data.json", "historical_prompts.json"]
        )
        if not success:
            print("❌ Evaluation failed")
            sys.exit(1)
    else:
        print("\n⏭️ Step 2: Skipping evaluation")
    
    # Step 3: Run hybrid replay
    print("\n🔄 Step 3: Running hybrid replay engine")
    run_hybrid_replay(
        input_file=input_file,
        output_file=args.output,
        candidate_models=candidate_models
    )
    
    print(f"\n{'='*60}")
    print("✅ PIPELINE COMPLETE")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
