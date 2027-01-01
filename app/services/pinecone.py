"""Pinecone integration — real Pinecone REST API via httpx.

Two modes:
- Sprites gateway (preferred on the Sprite): PINECONE_GATEWAY_URL is the
  per-connector Fly gateway URL; the gateway holds the API key, so no
  Api-Key header is sent. The index is addressed BY NAME:
    GET  {gw}/indexes/{name}                          describe index
    POST {gw}/indexes/{name}/describe_index_stats
    POST {gw}/indexes/{name}/vectors/upsert
    POST {gw}/indexes/{name}/query
    POST {gw}/indexes/{name}/vectors/delete
    POST {gw}/embed                                   hosted inference
- Direct: PINECONE_API_KEY + control plane (api.pinecone.io) host
  discovery, then data-plane calls against the index host.

Embeddings: Pinecone hosted inference (POST /embed) is tried first when
Pinecone is configured; otherwise an OpenAI-compatible embeddings
endpoint (EMBEDDING_* env) is used. The hosted model
multilingual-e5-large produces 1024-dimension vectors — the index must
be created at that dimension (no hosted model produces 1536).

Validation: index existence and vector dimension are checked honestly and
a mismatch is reported, never silently worked around.

VoiceOps indexes ops events in the "voiceops" namespace — never in the
VoiceLedger namespace. One vector per event.
"""
from __future__ import annotations

import httpx

from app import config
from app.core.logging import get_logger

log = get_logger("pinecone")


class PineconeError(Exception):
    pass


class PineconeClient:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client
        self._host: str | None = config.PINECONE_HOST or None

    def _client_or_new(self) -> httpx.AsyncClient:
        return self._client or httpx.AsyncClient(timeout=60.0)

    def _gateway_base(self) -> str | None:
        """Per-connector gateway URL, or the legacy shared-gateway layout."""
        if config.PINECONE_GATEWAY_URL:
            return config.PINECONE_GATEWAY_URL
        if config.SPRITES_GATEWAY_URL:
            return f"{config.SPRITES_GATEWAY_URL}/pinecone"
        return None

    def _control_base(self) -> str:
        return self._gateway_base() or "https://api.pinecone.io"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        # In gateway mode the gateway handles auth — never send a key.
        if not self._gateway_base() and config.PINECONE_API_KEY:
            headers["Api-Key"] = config.PINECONE_API_KEY
        return headers

    async def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        client = self._client_or_new()
        own = self._client is None
        try:
            resp = await client.request(method, url, **kwargs)
            if resp.status_code >= 400:
                raise PineconeError(f"Pinecone {method} {url} -> {resp.status_code}: {resp.text[:300]}")
            return resp
        finally:
            if own:
                await client.aclose()

    # -- discovery / validation ------------------------------------------------
    async def discover_host(self) -> str:
        """Direct mode only: resolve the index data-plane host."""
        if self._host:
            return self._host
        resp = await self._request(
            "GET", f"{self._control_base()}/indexes/{config.PINECONE_INDEX_NAME}",
            headers=self._headers())
        host = resp.json().get("host")
        if not host:
            raise PineconeError("Pinecone index has no host in control-plane response")
        self._host = f"https://{host}"
        return self._host

    async def _index_base(self) -> str:
        """Base URL for data-plane calls against the configured index."""
        gateway = self._gateway_base()
        if gateway:
            return f"{gateway}/indexes/{config.PINECONE_INDEX_NAME}"
        return await self.discover_host()

    async def check_status(self) -> dict:
        """Validate index exists and dimension matches. Honest status dict."""
        if not config.pinecone_configured():
            return {"status": "not_configured", "detail": "No Pinecone gateway / API key / index configured."}
        try:
            resp = await self._request(
                "GET", f"{self._control_base()}/indexes/{config.PINECONE_INDEX_NAME}",
                headers=self._headers())
            info = resp.json()
            dim = info.get("dimension")
            if dim is not None and dim != config.EMBEDDING_DIMENSION:
                return {
                    "status": "failed",
                    "detail": f"Dimension mismatch: index is {dim}, embedding model produces {config.EMBEDDING_DIMENSION}.",
                    "dimension": dim,
                }
            base = await self._index_base()
            stats = await self._request("POST", f"{base}/describe_index_stats",
                                        headers=self._headers(), json={})
            total = stats.json().get("totalVectorCount", 0)
            return {
                "status": "connected",
                "detail": f"Index {config.PINECONE_INDEX_NAME} reachable, {total} vectors, dimension {dim}.",
                "dimension": dim,
                "total_vectors": total,
            }
        except Exception as exc:  # noqa: BLE001
            log.warning("pinecone status check failed: %s", exc)
            return {"status": "failed", "detail": "Pinecone connection check failed."}

    # -- embeddings ---------------------------------------------------------------
    async def embed(self, texts: list[str], input_type: str = "query") -> list[list[float]]:
        """Embed texts. input_type is "query" for questions, "passage" for
        ops events (the e5 model is asymmetric)."""
        if not texts:
            return []
        # Pinecone hosted inference first, via gateway or direct key.
        if self._gateway_base() or config.PINECONE_API_KEY:
            try:
                resp = await self._request(
                    "POST", f"{self._control_base()}/embed",
                    headers=self._headers(),
                    json={"model": config.PINECONE_EMBED_MODEL,
                          "inputs": [{"text": t} for t in texts],
                          "parameters": {"input_type": input_type, "truncate": "END"}},
                )
                vectors = [item["values"] for item in resp.json()["data"]]
                self._validate_dimensions(vectors)
                return vectors
            except PineconeError as exc:
                if not config.EMBEDDING_API_KEY:
                    raise
                log.warning("pinecone hosted inference failed, falling back: %s", exc)
        if not config.EMBEDDING_API_KEY:
            raise PineconeError("No embedding provider available (no Pinecone hosted inference and no EMBEDDING_API_KEY).")
        resp = await self._request(
            "POST", f"{config.EMBEDDING_BASE_URL.rstrip('/')}/embeddings",
            headers={"Authorization": f"Bearer {config.EMBEDDING_API_KEY}"},
            json={"model": config.EMBEDDING_MODEL, "input": texts},
        )
        vectors = [item["embedding"] for item in resp.json()["data"]]
        self._validate_dimensions(vectors)
        return vectors

    @staticmethod
    def _validate_dimensions(vectors: list[list[float]]) -> None:
        for vec in vectors:
            if len(vec) != config.EMBEDDING_DIMENSION:
                raise PineconeError(
                    f"Embedding dimension mismatch: model produced {len(vec)}, "
                    f"index expects {config.EMBEDDING_DIMENSION}.")

    # -- vector ops -----------------------------------------------------------------
    async def upsert(self, vectors: list[dict]) -> None:
        """vectors: [{id, values, metadata}]. Pinecone rejects null
        metadata values, so None entries are stripped before sending."""
        cleaned = []
        for vec in vectors:
            metadata = {k: v for k, v in (vec.get("metadata") or {}).items() if v is not None}
            cleaned.append({"id": vec["id"], "values": vec["values"], "metadata": metadata})
        base = await self._index_base()
        await self._request(
            "POST", f"{base}/vectors/upsert",
            headers=self._headers(),
            json={"vectors": cleaned, "namespace": config.PINECONE_NAMESPACE},
        )

    async def query(self, vector: list[float], top_k: int, filter_: dict | None = None) -> list[dict]:
        base = await self._index_base()
        body: dict = {
            "vector": vector,
            "topK": top_k,
            "includeMetadata": True,
            "includeValues": False,
            "namespace": config.PINECONE_NAMESPACE,
        }
        if filter_:
            body["filter"] = filter_
        resp = await self._request("POST", f"{base}/query", headers=self._headers(), json=body)
        return resp.json().get("matches", [])

    async def delete_by_event(self, event_id: str) -> None:
        """Delete all vectors for an event so deleted events can never be cited."""
        base = await self._index_base()
        await self._request(
            "POST", f"{base}/vectors/delete",
            headers=self._headers(),
            json={"filter": {"event_id": {"$eq": event_id}},
                  "namespace": config.PINECONE_NAMESPACE},
        )
