"""
Portkey Replay Module

Handles real API calls to replay historical prompts through different models.
"""

import os
import time
from dotenv import load_dotenv
from portkey_ai import Portkey

load_dotenv()


def get_portkey_client():
    """Get Portkey client with API key from environment."""
    api_key = "CV5juRY989Kuw5IXc2dvJMbXnfPq"
    return Portkey(api_key=api_key)


def replay_with_portkey(prompt_record, model_tuple, original_response=None):
    """
    Replay a prompt using Portkey and optionally evaluate quality.
    
    Args:
        prompt_record: Dict with prompt_id, user_prompt, system_prompt
        model_tuple: Tuple of (model_name, provider) e.g. ("gpt-4o", "openai")
        original_response: The historical response text for quality comparison
    
    Returns:
        Dict with response data, metrics, and quality score
    """
    from scorer import QualityScorer
    
    portkey = get_portkey_client()
    model_name, provider = model_tuple
    portkey_model = f"@{provider}/{model_name}"
    
    # Use system prompt if available
    system_prompt = prompt_record.get("system_prompt", "")
    
    start_time = time.time()

    try:
        # Build messages
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt_record["user_prompt"]})
        
        # Build params
        params = {
            "model": portkey_model,
            "messages": messages,
            "temperature": 0.2
        }
        
        if provider == "openai":
            params["max_completion_tokens"] = 500
        else:
            params["max_tokens"] = 500
        
        response = portkey.chat.completions.create(**params)
        generated_text = response.choices[0].message.content if response.choices else None
        
        # New: Quality Evaluation
        quality_info = {"score": 0.5, "reasoning": "No original response for comparison."}
        if original_response and generated_text:
            quality_info = QualityScorer.llm_as_judge(
                portkey, 
                original_response, 
                generated_text, 
                prompt_record["user_prompt"]
            )

        return {
            "prompt_id": prompt_record["prompt_id"],
            "model": model_name,
            "provider": provider,
            "response": generated_text,
            "quality_score": quality_info["score"],
            "quality_reasoning": quality_info["reasoning"],
            "latency_ms": int((time.time() - start_time) * 1000),
            "tokens_in": response.usage.prompt_tokens if response.usage else None,
            "tokens_out": response.usage.completion_tokens if response.usage else None,
            "cost": getattr(response.usage, 'cost', None) if response.usage else None,
            "refused": False,
            "error": None
        }

    except Exception as e:
        return {
            "prompt_id": prompt_record["prompt_id"],
            "model": model_name,
            "provider": provider,
            "response": None,
            "quality_score": 0,
            "latency_ms": int((time.time() - start_time) * 1000) if start_time else None,
            "tokens_in": None,
            "tokens_out": None,
            "cost": None,
            "refused": True,
            "error": str(e)
        }
