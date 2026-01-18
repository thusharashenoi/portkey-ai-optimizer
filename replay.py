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
    api_key = os.getenv("PORTKEY_API_KEY")
    if not api_key:
        raise ValueError("PORTKEY_API_KEY not set in environment")
    return Portkey(api_key=api_key)


def replay_with_portkey(prompt_record, model_tuple):
    """
    Replay a prompt using Portkey.
    
    Args:
        prompt_record: Dict with prompt_id, user_prompt, system_prompt
        model_tuple: Tuple of (model_name, provider) e.g. ("gpt-4o", "openai")
    
    Returns:
        Dict with response data and metrics
    """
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
        
        # Build params - OpenAI newer models use max_completion_tokens
        params = {
            "model": portkey_model,
            "messages": messages,
            "temperature": 0.2
        }
        
        # Use appropriate token limit param based on provider
        if provider == "openai":
            params["max_completion_tokens"] = 500
        else:
            params["max_tokens"] = 500
        
        response = portkey.chat.completions.create(**params)

        return {
            "prompt_id": prompt_record["prompt_id"],
            "model": model_name,
            "provider": provider,
            "response": response.choices[0].message.content if response.choices else None,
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
            "latency_ms": int((time.time() - start_time) * 1000) if start_time else None,
            "tokens_in": None,
            "tokens_out": None,
            "cost": None,
            "refused": True,
            "error": str(e)
        }
