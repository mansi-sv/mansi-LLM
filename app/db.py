"""
Postgres-backed interaction log.

Every /chat call is logged with full prompt/response/cost/latency metadata so
production incidents ("why did cost spike," "which user triggered slow
responses") can be root-caused later - the same RCA discipline used for
infra incidents.

If DATABASE_URL is not set, falls back to a no-op logger so the service still
runs locally without a database (useful for quick demos / CI).
"""

import os
import logging

logger = logging.getLogger("mansi-llm.db")

DATABASE_URL = os.getenv("DATABASE_URL")

_pool = None


async def init_db():
    global _pool
    if not DATABASE_URL:
        logger.warning("DATABASE_URL not set - interaction logging disabled (no-op mode).")
        return

    import asyncpg

    _pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=5)
    async with _pool.acquire() as conn:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS llm_interactions (
                request_id UUID PRIMARY KEY,
                user_id TEXT NOT NULL,
                prompt TEXT NOT NULL,
                completion TEXT NOT NULL,
                prompt_tokens INT NOT NULL,
                completion_tokens INT NOT NULL,
                cost_usd DOUBLE PRECISION NOT NULL,
                latency_ms DOUBLE PRECISION NOT NULL,
                created_at TIMESTAMPTZ DEFAULT now()
            )
            """
        )


async def log_interaction(
    request_id: str,
    user_id: str,
    prompt: str,
    completion: str,
    prompt_tokens: int,
    completion_tokens: int,
    cost_usd: float,
    latency_ms: float,
):
    if _pool is None:
        return  # no-op mode

    async with _pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO llm_interactions
                (request_id, user_id, prompt, completion, prompt_tokens, completion_tokens, cost_usd, latency_ms)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            """,
            request_id, user_id, prompt, completion, prompt_tokens, completion_tokens, cost_usd, latency_ms,
        )
