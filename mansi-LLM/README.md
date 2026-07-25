# mansi-LLM

A production-style **LLM inference service** with full observability, cost tracking, and rate limiting — built to apply DevOps/SRE operating discipline (monitoring, IaC, CI/CD, incident-ready logging) to an **LLMOps** workload.

## Why this exists

Most "call an LLM API" demos stop at a single function call. This project treats an LLM endpoint the way a production service actually needs to be treated: containerized, deployed on Kubernetes, autoscaled, monitored for cost and latency, rate-limited, and shipped through CI/CD — the same operational rigor as any other production system.

## Architecture

```
                    ┌─────────────────────────────────────────┐
                    │              GitHub Actions               │
                    │   test → build image → push → helm deploy │
                    └───────────────────┬─────────────────────┘
                                        │
                                        ▼
┌───────────────────────────────────────────────────────────────────┐
│                        Azure Kubernetes Service (AKS)                │
│                                                                       │
│   ┌────────────┐      ┌──────────────────────┐      ┌────────────┐  │
│   │  FastAPI   │◄────►│  Rate Limiter (in-mem) │      │ Prometheus │  │
│   │  /chat     │      └──────────────────────┘      │  /metrics  │  │
│   │  /health   │──────────────────────────────────► │  scrape    │  │
│   │  /metrics  │                                     └─────┬──────┘  │
│   └─────┬──────┘                                            │        │
│         │                                              ┌────▼─────┐ │
│         │  logs prompt/response/cost/latency           │ Grafana  │ │
│         ▼                                              │dashboard │ │
│   ┌────────────┐                                        └──────────┘ │
│   │ PostgreSQL │      Secrets synced from Azure Key Vault             │
│   └────────────┘      via CSI driver (API keys, DB creds)             │
└───────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
                            OpenAI / Groq / local model
                             (pluggable LLM_PROVIDER)
```

## Features

| Concern | How it's handled |
|---|---|
| **Cost tracking** | Every request estimates prompt/completion token cost, exported as a `llm_cost_usd_total` Prometheus counter |
| **Latency monitoring** | `llm_request_latency_seconds` histogram supports p50/p95/p99 Grafana panels |
| **Rate limiting** | Per-user token-bucket limiter protects against runaway API spend |
| **Auditability** | Every prompt/response/cost/latency logged to Postgres for RCA on incidents |
| **IaC** | Terraform provisions AKS + Key Vault |
| **Packaging** | Helm chart with HPA, resource limits, readiness/liveness probes |
| **CI/CD** | GitHub Actions: test → build/push image → `helm upgrade` to AKS |
| **Provider-agnostic** | Swap `LLM_PROVIDER` between `mock` (zero cost, for local dev/demo), `openai`, or `groq` |

## Quickstart (local, zero API cost)

```bash
git clone https://github.com/mansi-sv/mansi-LLM.git
cd mansi-LLM
pip install -r requirements.txt
uvicorn app.main:app --reload
```

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Explain Kubernetes in one sentence", "user_id": "demo"}'
```

Check metrics:
```bash
curl http://localhost:8000/metrics
```

Run tests:
```bash
pytest tests/ -v
```

## Running with a real model

Set `LLM_PROVIDER=openai` (or `groq`) and the matching API key in `.env` (see `.env.example`). No code changes needed — the provider abstraction in `app/llm_client.py` handles it.

## Deploying to Kubernetes

```bash
# 1. Provision infra
cd terraform && terraform init && terraform apply

# 2. Build & push image
docker build -t ghcr.io/mansi-sv/mansi-llm:latest .
docker push ghcr.io/mansi-sv/mansi-llm:latest

# 3. Deploy
helm upgrade --install mansi-llm ./helm/mansi-llm --namespace mansi-llm --create-namespace
```

In practice this is automated end-to-end by `.github/workflows/ci-cd.yml` on every push to `main`.

## Roadmap / honest next steps

- Swap in-memory rate limiter for Redis so limits hold across multiple pod replicas
- Add prompt versioning (Git-tracked prompt templates) for reproducibility
- Add a Grafana dashboard JSON export to the repo
- Add streaming responses (SSE) for chat-style UX

## Author

Built by [Mansi Agarwal](https://github.com/mansi-sv) — DevOps/Platform Engineer extending Kubernetes, Terraform, and observability experience into LLMOps.
