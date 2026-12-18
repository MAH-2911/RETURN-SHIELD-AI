from dataclasses import dataclass
import hashlib
import math
import re
from typing import Any
import httpx
from app.chatbot.security import sanitize_error_message
from app.core.config import get_settings, resolve_chatbot_config

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"


@dataclass
class EmbeddingResult:
    vectors: list[list[float]]
    provider: str
    model: str
    dimensions: int
    is_fallback: bool
    warning: str | None = None


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [round(v / norm, 6) for v in vec]


def local_deterministic_embedding(text: str, dim: int = 768) -> list[float]:
    """Deterministic normalized hashed word+trigram projection used ONLY when external embedding API is unavailable."""
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9_\-]+", (text or "").lower())
    for tok in tokens:
        h = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest(), "little")
        idx = h % dim
        sign = 1.0 if ((h >> 12) & 1) == 0 else -1.0
        vec[idx] += sign * (1.5 if len(tok) >= 4 else 1.0)
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                th = int.from_bytes(hashlib.blake2b(tri.encode("utf-8"), digest_size=8).digest(), "little")
                vec[th % dim] += 0.35 * (1.0 if ((th >> 8) & 1) == 0 else -1.0)
    return _l2_normalize(vec)


class EmbeddingService:
    """Modular embedding provider defaulting to Gemini embeddings with transparent degraded fallback."""

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: str = "RETRIEVAL_DOCUMENT",
        db: Any | None = None,
    ) -> EmbeddingResult:
        if not texts:
            cfg = resolve_chatbot_config(db)
            return EmbeddingResult([], cfg["embedding_provider"], cfg["embedding_model"], cfg["embedding_dimensions"], False)

        settings = get_settings()
        cfg = resolve_chatbot_config(db)
        provider = cfg["embedding_provider"]
        model = cfg["embedding_model"]
        dim = int(cfg["embedding_dimensions"])
        api_key = (settings.GEMINI_API_KEY or settings.LLM_API_KEY or "").strip()

        if provider != "gemini" or not api_key:
            vectors = [local_deterministic_embedding(t, dim=dim) for t in texts]
            reason = "Gemini API key not configured; using local hashed projection fallback." if not api_key else f"Embedding provider '{provider}' using local fallback."
            return EmbeddingResult(
                vectors=vectors,
                provider="local_fallback",
                model="hashed-ngram-projection",
                dimensions=dim,
                is_fallback=True,
                warning=reason,
            )

        try:
            if len(texts) == 1:
                vec = self._embed_single_gemini(texts[0], model=model, dim=dim, task_type=task_type, api_key=api_key)
                return EmbeddingResult([vec], "gemini", model, len(vec), False)

            vectors: list[list[float]] = []
            # Batch up to 32 chunks per request to stay well within Gemini payload limits
            for start in range(0, len(texts), 32):
                batch = texts[start : start + 32]
                vectors.extend(
                    self._embed_batch_gemini(batch, model=model, dim=dim, task_type=task_type, api_key=api_key)
                )
            return EmbeddingResult(vectors, "gemini", model, len(vectors[0]) if vectors else dim, False)
        except Exception as exc:
            vectors = [local_deterministic_embedding(t, dim=dim) for t in texts]
            return EmbeddingResult(
                vectors=vectors,
                provider="local_fallback",
                model="hashed-ngram-projection",
                dimensions=dim,
                is_fallback=True,
                warning=f"Gemini embeddings unavailable ({sanitize_error_message(exc)}); local fallback used.",
            )

    def _embed_single_gemini(self, text: str, *, model: str, dim: int, task_type: str, api_key: str) -> list[float]:
        url = f"{GEMINI_API_BASE}/models/{model}:embedContent"
        payload = {
            "model": f"models/{model}",
            "content": {"parts": [{"text": text[:6000]}]},
            "taskType": task_type,
            "outputDimensionality": dim,
        }
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, headers={"x-goog-api-key": api_key, "Content-Type": "application/json"}, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"Gemini embedContent HTTP {resp.status_code}")
        values = ((resp.json().get("embedding") or {}).get("values")) or []
        if not values:
            raise RuntimeError("Empty embedding vector from Gemini embedContent")
        return _l2_normalize([float(x) for x in values])

    def _embed_batch_gemini(self, texts: list[str], *, model: str, dim: int, task_type: str, api_key: str) -> list[list[float]]:
        url = f"{GEMINI_API_BASE}/models/{model}:batchEmbedContents"
        requests = [
            {
                "model": f"models/{model}",
                "content": {"parts": [{"text": t[:6000]}]},
                "taskType": task_type,
                "outputDimensionality": dim,
            }
            for t in texts
        ]
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(
                url,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json={"requests": requests},
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"Gemini batchEmbedContents HTTP {resp.status_code}")
        embeddings = resp.json().get("embeddings") or []
        if len(embeddings) != len(texts):
            raise RuntimeError("Batch embedding count mismatch from Gemini")
        return [_l2_normalize([float(x) for x in (item.get("values") or [])]) for item in embeddings]


embedding_service = EmbeddingService()
