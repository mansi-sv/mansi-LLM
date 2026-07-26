"""
Thin LLM provider abstraction.

Ships with a zero-cost "mock" provider so the whole stack runs and can be
demoed/tested without any API key. Swap LLM_PROVIDER=openai (or groq) and
set the matching API key env var to hit a real model.
"""

import os
import asyncio
from dataclasses import dataclass

# Rough public per-token pricing used only to *estimate* cost for the metrics
# demo. Not billing-accurate - update to match whatever provider you use.
PRICING_PER_1K_TOKENS = {
    "mock": {"prompt": 0.0, "completion": 0.0},
    "openai": {"prompt": 0.0005, "completion": 0.0015},
    "groq": {"prompt": 0.0002, "completion": 0.0002},
}


@dataclass
class LLMResponse:
    completion: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float


def _estimate_tokens(text: str) -> int:
    # Cheap approximation: ~4 chars/token (avoids pulling in a tokenizer dependency).
    return max(1, len(text) // 4)


class LLMClient:
    def __init__(self, provider: str = "mock"):
        self.provider = provider

    async def complete(self, prompt: str, max_tokens: int = 256) -> LLMResponse:
        if self.provider == "mock":
            return await self._mock_complete(prompt, max_tokens)
        elif self.provider == "openai":
            return await self._openai_complete(prompt, max_tokens)
        elif self.provider == "groq":
            return await self._groq_complete(prompt, max_tokens)
        else:
            raise ValueError(f"Unknown LLM_PROVIDER: {self.provider}")

    async def _mock_complete(self, prompt: str, max_tokens: int) -> LLMResponse:
        # Simulates network latency so latency metrics/dashboards have realistic data.
        await asyncio.sleep(0.15)
        completion = f"[mock completion for prompt of {len(prompt)} chars]"
        prompt_tokens = _estimate_tokens(prompt)
        completion_tokens = min(_estimate_tokens(completion), max_tokens)
        cost = self._cost(prompt_tokens, completion_tokens)
        return LLMResponse(completion, prompt_tokens, completion_tokens, cost)

    async def _openai_complete(self, prompt: str, max_tokens: int) -> LLMResponse:
        from openai import AsyncOpenAI  # imported lazily so mock mode has no hard dependency

        client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
        resp = await client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            messages=[{"role": "user", "content": prompt}],
            max_tokens=max_tokens,
        )
        usage = resp.usage
        cost = self._cost(usage.prompt_tokens, usage.completion_tokens)
        return LLMResponse(
            resp.choices[0].message.content,
            usage.prompt_tokens,
            usage.completion_tokens,
            cost,
        )

    async def _groq_complete(self, prompt: str, max_tokens: int) -> LLMResponse:
        from groq import AsyncGroq  # imported lazily

        client = AsyncGroq(api_key=os.environ["GROQ_API_KEY"])
        resp = await client.chat.completions.create(
            model=os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
            messages=[{"role": "user", "content": prompt}],
            max_tokens=max_tokens,
        )
        usage = resp.usage
        cost = self._cost(usage.prompt_tokens, usage.completion_tokens)
        return LLMResponse(
            resp.choices[0].message.content,
            usage.prompt_tokens,
            usage.completion_tokens,
            cost,
        )

    def _cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        rates = PRICING_PER_1K_TOKENS.get(self.provider, PRICING_PER_1K_TOKENS["mock"])
        return (prompt_tokens / 1000) * rates["prompt"] + (completion_tokens / 1000) * rates["completion"]
