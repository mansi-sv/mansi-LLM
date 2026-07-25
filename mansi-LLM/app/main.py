"""
mansi-LLM: Production-style LLM inference service with observability.

Endpoints:
  POST /chat     - send a prompt, get a completion, with cost/latency tracked
  GET  /health   - liveness/readiness probe for Kubernetes
  GET  /metrics  - Prometheus scrape endpoint

Design notes:
  - Token usage and cost are estimated per request and exported as Prometheus metrics,
    so LLM spend can be tracked in Grafana the same way infra cost is tracked today.
  - Request latency is tracked as a histogram to support p50/p95/p99 dashboards.
  - A simple in-memory token-bucket rate limiter protects against runaway cost from
    a single client - the same "cost governance" concern that comes up with any
    metered external API.
  - Prompts/responses/metadata are logged to Postgres for auditability, so incidents
    can be root-caused the same way production incidents are today.
"""

import os
import time
import uuid
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from fastapi.responses import Response

from app.llm_client import LLMClient, LLMResponse
from app.rate_limiter import TokenBucketRateLimiter
from app.db import init_db, log_interaction

# ---------------------------------------------------------------------------
# Config (override via environment variables / Kubernetes ConfigMap-Secret)
# ---------------------------------------------------------------------------
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mock")  # "mock" | "openai" | "groq"
RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "30"))

llm_client = LLMClient(provider=LLM_PROVIDER)
rate_limiter = TokenBucketRateLimiter(capacity=RATE_LIMIT_PER_MIN, refill_per_sec=RATE_LIMIT_PER_MIN / 60)

# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------
REQUEST_COUNT = Counter(
    "llm_requests_total", "Total number of LLM chat requests", ["status"]
)
REQUEST_LATENCY = Histogram(
    "llm_request_latency_seconds", "Latency of LLM chat requests in seconds"
)
TOKENS_USED = Counter(
    "llm_tokens_total", "Total tokens consumed", ["direction"]  # direction = prompt|completion
)
COST_USD = Counter(
    "llm_cost_usd_total", "Estimated cumulative cost in USD"
)
RATE_LIMITED_COUNT = Counter(
    "llm_rate_limited_total", "Requests rejected due to rate limiting"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="mansi-LLM", version="0.1.0", lifespan=lifespan)


class ChatRequest(BaseModel):
    prompt: str
    user_id: Optional[str] = "anonymous"
    max_tokens: Optional[int] = 256


class ChatResponse(BaseModel):
    request_id: str
    completion: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    latency_ms: float


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, request: Request):
    request_id = str(uuid.uuid4())

    if not rate_limiter.allow(req.user_id):
        RATE_LIMITED_COUNT.inc()
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Try again shortly.")

    start = time.perf_counter()
    try:
        result: LLMResponse = await llm_client.complete(req.prompt, max_tokens=req.max_tokens)
    except Exception as exc:  # noqa: BLE001 - surfaced to caller intentionally
        REQUEST_COUNT.labels(status="error").inc()
        raise HTTPException(status_code=502, detail=f"LLM provider error: {exc}") from exc
    latency = time.perf_counter() - start

    REQUEST_COUNT.labels(status="success").inc()
    REQUEST_LATENCY.observe(latency)
    TOKENS_USED.labels(direction="prompt").inc(result.prompt_tokens)
    TOKENS_USED.labels(direction="completion").inc(result.completion_tokens)
    COST_USD.inc(result.estimated_cost_usd)

    await log_interaction(
        request_id=request_id,
        user_id=req.user_id,
        prompt=req.prompt,
        completion=result.completion,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        cost_usd=result.estimated_cost_usd,
        latency_ms=latency * 1000,
    )

    return ChatResponse(
        request_id=request_id,
        completion=result.completion,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        estimated_cost_usd=result.estimated_cost_usd,
        latency_ms=latency * 1000,
    )
