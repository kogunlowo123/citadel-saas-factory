# Models — Multi-Model AI Routing

2 providers (Anthropic, Ollama) and 5 tiers in the routing table. Agent definitions reference tiers, not specific models. Provider configuration files for five providers (Anthropic, OpenAI, Google, OpenRouter, Ollama) live in `.claude/agents/providers/`; only the two in `routing.yaml` are routed to by default.

## Files

| File | Purpose |
|------|---------|
| `catalog.yaml` | All model definitions with capabilities |
| `routing.yaml` | Tier-based routing rules |
| `embeddings.yaml` | Embedding model configuration |
| `vision.yaml` | Vision model configuration |
| `rerankers.yaml` | Reranker model configuration |
| `engines/` | Engine configs (paid, free, local) |

## Tiers

| Tier | Default Model | Use Case |
|------|---------------|----------|
| `reasoning_deep` | `claude-opus-4-20250514` | Architecture, strategy, security analysis |
| `reasoning_fast` | `claude-sonnet-4-20250514` | Development, code generation, reviews |
| `cheap_fast` | `claude-haiku-4-5-20251001` | Content generation, simple high-volume tasks |
| `rag_specialist` | `claude-sonnet-4-20250514` | RAG generation with citation grounding |
| `local_only` | `ollama/llama3.1` | Budget-exceeded fallback, local models only |

## Switch Engine

```bash
bash models/engines/switch-engine.sh local   # Ollama (free)
bash models/engines/switch-engine.sh paid    # Anthropic/OpenAI
bash models/engines/switch-engine.sh free    # OpenRouter free tier
```

## Add a Provider

1. Add model entry to `catalog.yaml`
2. Map to tier in `routing.yaml`
3. Add API key to `.env`
