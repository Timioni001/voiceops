"""Box integration — real Box REST API via httpx.

Auth: OAuth access token from env (BOX_ACCESS_TOKEN), refreshed with
BOX_REFRESH_TOKEN / BOX_CLIENT_ID / BOX_CLIENT_SECRET when present.
When BOX_GATEWAY_URL is set, requests go through the Fly Sprites gateway
for Box (per-connector URL, already includes /box/<id>); the gateway holds
the OAuth credentials, so no token is needed locally. The legacy
SPRITES_GATEWAY_URL shared-gateway layout is kept as a fallback.

Text extraction: PDF via pypdf, DOCX via python-docx, TXT/MD direct.
Keys are never written to disk and never appear in logs.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

import httpx
from pypdf import PdfReader

from app import config
from app.core.logging import get_logger

log = get_logger("box")

SUPPORTED_EXTS = {".pdf", ".docx", ".txt", ".md"}


@dataclass
class BoxFile:
    id: str
    name: str
    size: int | None = None
    modified_at: str | None = None
    etag: str | None = None  # Box file version identifier
    sha1: str | None = None


class BoxError(Exception):
    pass


class BoxClient:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client
        self._access_token = config.BOX_ACCESS_TOKEN

    # -- plumbing ---------------------------------------------------------------
    def _base(self) -> str:
        # Per-connector gateway URL already includes /box/<id>; the Box API
        # lives under /2.0 on it. Legacy shared gateway appends /box.
        if config.BOX_GATEWAY_URL:
            return f"{config.BOX_GATEWAY_URL}/2.0"
        if config.SPRITES_GATEWAY_URL:
            return f"{config.SPRITES_GATEWAY_URL}/box"
        return config.BOX_API_BASE

    def _upload_base(self) -> str:
        # Direct uploads live under /upload on the per-connector gateway URL.
        if config.BOX_GATEWAY_URL:
            return f"{config.BOX_GATEWAY_URL}/upload"
        if config.SPRITES_GATEWAY_URL:
            return f"{config.SPRITES_GATEWAY_URL}/box/upload"
        return config.BOX_UPLOAD_BASE

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._access_token:
            headers["Authorization"] = f"Bearer {self._access_token}"
        return headers

    def _client_or_new(self) -> httpx.AsyncClient:
        return self._client or httpx.AsyncClient(timeout=60.0)

    async def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        client = self._client_or_new()
        own = self._client is None
        try:
            resp = await client.request(method, url, headers=self._headers(), **kwargs)
            if resp.status_code == 401 and config.BOX_REFRESH_TOKEN and config.BOX_CLIENT_ID:
                await self._refresh_token(client)
                resp = await client.request(method, url, headers=self._headers(), **kwargs)
            if resp.status_code >= 400:
                raise BoxError(f"Box API {method} {url} -> {resp.status_code}: {resp.text[:300]}")
            return resp
        finally:
            if own:
                await client.aclose()

    async def _refresh_token(self, client: httpx.AsyncClient) -> None:
        resp = await client.post(
            "https://api.box.com/oauth2/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": config.BOX_REFRESH_TOKEN,
                "client_id": config.BOX_CLIENT_ID,
                "client_secret": config.BOX_CLIENT_SECRET,
            },
        )
        if resp.status_code != 200:
            raise BoxError(f"Box token refresh failed: {resp.status_code}")
        data = resp.json()
        self._access_token = data["access_token"]
        log.info("box token refreshed")

    # -- status -------------------------------------------------------------------
    async def check_status(self) -> dict:
        """Connection status check. Returns a status dict, never raises.

        The response carries only generic status: no account name, login
        or email ever leaves the server — the public site must not show
        whose Box account is connected."""
        if not config.box_configured():
            return {"status": "not_configured", "detail": "No Box credentials configured."}
        try:
            resp = await self._request("GET", f"{self._base()}/users/me")
            resp.json()  # proves the credentials work; the identity is discarded
            return {
                "status": "connected",
                "detail": "Box is connected. Transcripts are archived to Box.",
            }
        except Exception as exc:  # noqa: BLE001 - surfaced honestly to UI
            log.warning("box status check failed: %s", exc)
            return {"status": "failed", "detail": "Box connection check failed."}

    # -- listing / metadata -------------------------------------------------------
    async def list_folder(self, folder_id: str | None = None) -> list[BoxFile]:
        folder_id = folder_id or config.BOX_FOLDER_ID
        resp = await self._request(
            "GET", f"{self._base()}/folders/{folder_id}/items",
            params={"limit": 1000, "fields": "id,name,size,modified_at,etag,sha1,type"},
        )
        files = []
        for entry in resp.json().get("entries", []):
            if entry.get("type") != "file":
                continue
            files.append(
                BoxFile(
                    id=entry["id"],
                    name=entry["name"],
                    size=entry.get("size"),
                    modified_at=entry.get("modified_at"),
                    etag=entry.get("etag"),
                    sha1=entry.get("sha1"),
                )
            )
        return files

    async def get_file(self, file_id: str) -> BoxFile:
        resp = await self._request(
            "GET", f"{self._base()}/files/{file_id}",
            params={"fields": "id,name,size,modified_at,etag,sha1"},
        )
        d = resp.json()
        return BoxFile(id=d["id"], name=d["name"], size=d.get("size"),
                       modified_at=d.get("modified_at"), etag=d.get("etag"), sha1=d.get("sha1"))

    # -- download + extraction ------------------------------------------------------
    async def download(self, file_id: str) -> bytes:
        resp = await self._request("GET", f"{self._base()}/files/{file_id}/content")
        return resp.content

    @staticmethod
    def extract_text(filename: str, data: bytes) -> tuple[str, list[int]]:
        """Return (full_text, page_numbers_per_section). page list maps
        section index -> page number for PDFs; 1 for plain text."""
        name = filename.lower()
        if name.endswith(".pdf"):
            reader = PdfReader(io.BytesIO(data))
            pages = []
            for i, page in enumerate(reader.pages, start=1):
                pages.append((i, page.extract_text() or ""))
            text = "\n".join(t for _, t in pages)
            return text, [p for p, _ in pages]
        if name.endswith(".docx"):
            from docx import Document

            doc = Document(io.BytesIO(data))
            text = "\n".join(p.text for p in doc.paragraphs)
            return text, [1]
        if name.endswith((".txt", ".md")):
            return data.decode("utf-8", errors="replace"), [1]
        raise BoxError(f"Unsupported file type for extraction: {filename}")

    # -- upload (transcript export) ---------------------------------------------------
    async def ensure_folder(self, name: str, parent_id: str = "0") -> str:
        """Find or create a folder by name under parent. Returns folder id."""
        resp = await self._request(
            "GET", f"{self._base()}/folders/{parent_id}/items",
            params={"limit": 1000, "fields": "id,name,type"},
        )
        for entry in resp.json().get("entries", []):
            if entry.get("type") == "folder" and entry.get("name") == name:
                return entry["id"]
        resp = await self._request(
            "POST", f"{self._base()}/folders",
            json={"name": name, "parent": {"id": parent_id}},
        )
        return resp.json()["id"]

    async def upload_text(self, folder_id: str, filename: str, content: str) -> str:
        """Upload a text file. Returns the new Box file id."""
        files = {"file": (filename, content.encode("utf-8"), "text/plain")}
        data = {"attributes": f'{{"name": "{filename}", "parent": {{"id": "{folder_id}"}}}}'}
        client = self._client_or_new()
        own = self._client is None
        try:
            resp = await client.post(
                f"{self._upload_base()}/files/content",
                headers=self._headers(), files=files, data=data,
            )
            if resp.status_code == 409:
                # File exists — upload a new version instead.
                existing = resp.json()["entries"][0]["id"]
                resp = await client.post(
                    f"{self._upload_base()}/files/{existing}/content",
                    headers=self._headers(), files=files,
                )
            if resp.status_code >= 400:
                raise BoxError(f"Box upload failed: {resp.status_code}: {resp.text[:300]}")
            return resp.json()["entries"][0]["id"]
        finally:
            if own:
                await client.aclose()
