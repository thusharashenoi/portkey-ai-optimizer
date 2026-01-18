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


class QualityScorer:
    """Expert evaluator for LLM output quality."""

    @staticmethod
    def semantic_similarity(original: str, generated: str) -> float:
        """Structural/keyword based similarity fallback."""
        if not original or not generated:
            return 0.0
        
        orig_words = set(original.lower().split())
        gen_words = set(generated.lower().split())
        
        if not orig_words:
            return 0.0
            
        intersection = orig_words.intersection(gen_words)
        # Jaccard similarity as a simple baseline
        score = len(intersection) / len(orig_words)
        return min(1.0, score * 1.5) # Boosted as literal matches are harder

    @staticmethod
    def llm_as_judge(portkey_client, original: str, generated: str, prompt: str) -> dict:
        """
        Use an LLM Council (3 models) to evaluate the generated response against the original.
        Averages scores to avoid bias.
        """
        eval_prompt = f"""
        Evaluation Task: Compare a generated AI response against the original historical response.
        
        User Prompt: {prompt}
        Original Response: {original}
        Generated Response: {generated}
        
        Rate the Generated Response on a scale of 0 to 1 based on:
        1. Factuality: Does it retain the core information?
        2. Tone: Does it match the original context/intent?
        3. Accuracy: Is it a valid answer to the prompt?
        
        Return ONLY a JSON object:
        {{
            "score": float (0.0 to 1.0),
            "reasoning": "brief explanation"
        }}
        """
        
        council_models = [
            "@anthropic/claude-sonnet-4-20250514",
            "@openai/gpt-4o",
            "@openai/gpt-3.5-turbo"
        ]
        
        scores = []
        reasonings = []
        
        import json
        import re
        
        for model in council_models:
            try:
                eval_response = portkey_client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": eval_prompt}],
                    max_tokens=200,
                    temperature=0.1
                )
                
                content = eval_response.choices[0].message.content
                match = re.search(r'\{.*\}', content, re.DOTALL)
                if match:
                    data = json.loads(match.group(0))
                    scores.append(float(data.get("score", 0.5)))
                    reasonings.append(f"[{model.split('/')[-1]}]: {data.get('reasoning', 'No reasoning provided.')}")
            except Exception as e:
                print(f"⚠️ Council member {model} failed: {e}")
        
        if scores:
            avg_score = sum(scores) / len(scores)
            consolidated_reasoning = " | ".join(reasonings)
            return {
                "score": round(avg_score, 2),
                "reasoning": consolidated_reasoning
            }
            
        # Fallback to semantic similarity
        sim = QualityScorer.semantic_similarity(original, generated)
        return {
            "score": round(sim, 2),
            "reasoning": "Fallback to semantic similarity (Council unavailable)."
        }
