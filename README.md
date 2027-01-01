# VoiceOps — Talk to your infrastructure.

Connect your GitHub, ask about your systems. Ask by voice or text what
changed in production and get an answer backed by the exact log line,
commit or status check. Every factual claim cites its source — or VoiceOps
says so plainly:

> I couldn't find sufficient evidence in your connected systems to answer that question.

**Read-only.** VoiceOps observes; it does not change your systems. It never
deploys, restarts or mutates a live system.

Built for the Fly.io Hack-mas hackathon (Dec 26, 2026 – Jan 1, 2027), running
on a Fly.io Sprite with GitHub, Box, Pinecone and Deepgram connected through
the Sprites gateway.

## One Sprite, one workspace

VoiceOps is a product for anybody, not one person's dashboard. Each person
runs their own Sprite with their own connectors — that is the Fly model.
There are no multi-user accounts: the Sprite is the workspace.

A new workspace opens **clean and empty**: no projects, no events, no seeded
data. The front page says "Connect GitHub to see your systems" and offers a
clear Connect GitHub action. Sample data is opt-in only, clearly labelled
Sample, and removable in one tap.

## What it answers

- "What changed in production today?" — recent commits and status events, quoted verbatim with commit SHA, author and time.
- "Is my site up right now?" — a fresh live HTTP check at answer time (status code, response time, timestamp). Never a cached result.
- "What did the last deploy do?" — the most recent deploy/commit events.
- "What broke last?" — the most recent failure-related events on record.
- Anything else it has no evidence for is refused with the exact sentence above. Nothing is invented.

## GitHub Action — keep VoiceOps fresh on every push

VoiceOps can also learn about commits the moment they land, without
waiting for a manual sync. A GitHub Action in this repo
(`.github/workflows/voiceops-sync.yml`) runs on every push to any branch
(and on manual dispatch) and POSTs the push payload to the Sprite's
webhook endpoint `POST /api/github/webhook`, via the small stdlib-only
script `.github/scripts/voiceops_sync.py`. Each commit becomes a citable
event in the exact format the gateway sync uses
(`github:{owner}/{repo}:{sha}`), so Action-ingested and gateway-synced
commits are the same event — re-posting a payload never duplicates one.
Commits land in VoiceOps within seconds and can be cited in answers.

> **The repo does not exist on GitHub yet.** `Timioni001/voiceops` still
> has to be created (public) and the Muse GitHub App installed on it
> before this Action can run anywhere. Everything below is ready in this
> repo; the Action starts working on the first push after setup.

### Setup

1. **Create the repo (Emmanuel's step).** Create `Timioni001/voiceops`
   on GitHub, **public**, and install the Muse GitHub App on it. Then
   push this code to it.
2. **Set the repo secrets** (repo Settings → Secrets and variables →
   Actions → New repository secret):
   - `VOICEOPS_URL` — `https://voiceledger-voiceops-b3dqm.sprites.app`
   - `VOICEOPS_INGEST_TOKEN` — a long random token (see step 3). This
     must be the **same value** as the Sprite secret.
3. **Set the Sprite secret** on the `voiceledger-voiceops` Sprite:
   add `VOICEOPS_INGEST_TOKEN` with the same value to the service env
   (under `process.env`, where the other secrets live) and restart the
   service. Generate the token with, e.g.:
   ```bash
   python3 -c "import secrets; print(secrets.token_hex(32))"
   ```
   Never commit the token, and never paste it into chat, logs or issues.
4. **Push.** The Action runs on the next push. Check the run in the
   repo's Actions tab: it prints
   `synced N commit(s) from <owner>/<repo> — stored=…, indexed=…, events_indexed=…`.

### Security

- The webhook accepts **only** `Authorization: Bearer <token>`, compared
  in constant time. Missing or wrong token → `401`. If the token is not
  set on the server at all, the endpoint refuses to run → `503`.
- The token and the `Authorization` header are never logged, and the
  Action script never prints the token.
- The unauthenticated `POST /api/sync` endpoint is **not** used by the
  Action — do not point anything at it from the internet.
- Rate-limited like `/api/sync` (10/min per client by default).

### Verify

```bash
curl -s https://voiceledger-voiceops-b3dqm.sprites.app/api/status
# indexed_events goes up by the number of commits in the push
```

### Rotate the token

1. Generate a new token (`secrets.token_hex(32)`).
2. Update the `VOICEOPS_INGEST_TOKEN` repo secret **and** the Sprite
   secret to the new value, then restart the Sprite service.
3. Push a commit (or re-run the workflow) and confirm the run succeeds.
   Until both sides match, the webhook answers `401` and no events are
   stored — pushes are never silently lost, they fail loudly in the
   Actions log.

## How evidence works

1. **Connect GitHub.** In the Fly.io dashboard, add the GitHub connector
   (authorize it with your GitHub account, name prefix `voiceledger`), copy
   the gateway URL, and set it as `GITHUB_GATEWAY_URL` on the Sprite.
   VoiceOps then syncs recent commits from **your** connected account
   (`POST /api/github/sync`) — never from a hardcoded owner or repo list.
2. **Events are indexed** into Pinecone (index `voiceledger-1024`,
   namespace `voiceops`, 1024-dim hosted embeddings) and stored in SQLite
   as the citable registry. A citation resolves to exactly one event row,
   shown verbatim in the Why? view. Deleted events can never be cited.
3. **Health checks run live.** "Is X up?" triggers a fresh HTTP request
   from the app at answer time; the result is stored as a health event and
   cited. The Systems panel runs fresh checks on demand for the monitored
   sites (configured with `MONITORED_SITES_JSON`, default: none).
4. **Answers are extractive.** Sentences are quoted from retrieved events
   only, with `[Source N]` markers. No LLM is involved, so no claim can
   appear without a source event behind it.

## Architecture

One Sprite, one FastAPI service, SQLite (WAL) on the persistent disk, and a
React + TypeScript frontend built with shadcn/ui (Radix primitives, Tailwind
CSS), served as static files by FastAPI. No external database, no queue.

```
app/
  main.py            FastAPI app, serves the React build (frontend/dist)
  config.py          env config (gateway URLs, index, limits, monitored sites)
  api/routes.py      /api/health, /api/status, /api/integrations, /api/sync,
                     /api/github/sync, /api/github/webhook, /api/systems, /api/chat, /api/voice/*,
                     /api/samples, conversations, citations, activity
  database/          SQLite migrations + repository (events, conversations,
                     messages, citations, audit, transcript exports)
  services/
    github.py        GitHub REST via the Sprites gateway (repos, commits)
    pinecone.py      Pinecone REST via the Sprites gateway (embed/query/upsert)
    deepgram.py      Deepgram STT (Nova-3) + TTS (aura-2-thalia-en) via gateway
    box.py           Box REST via gateway (transcript/audit archiving)
    samples.py       opt-in fictional sample data (labelled Sample, removable)
    health.py        live HTTP health checks for the monitored sites
    grounding.py     extractive answers over events, with citation integrity
    retrieval.py     tokenisation, coverage checks, TF-IDF local retriever
    ingestion.py     sync-feed validation + Pinecone indexing
    audit.py         audit log + Box transcript export
frontend/            React 19 + TypeScript (strict) + Vite + Tailwind v4
  src/lib/           typed API client (api.ts), types, error helper
  src/components/    shadcn/ui components (ui/), layout, composer, messages,
                     command palette, dialogs, brand
  src/components/views/  Ask, Systems, History, Activity
  tests/             Playwright smoke + axe accessibility tests
sprite/start.sh      Sprite start script (uvicorn on $PORT)
```

## Frontend

- shadcn/ui components (owned copies under `frontend/src/components/ui/`),
  Radix primitives via the `radix-ui` package, lucide icons, cmdk command
  palette, sonner toasts.
- Design system: InferAI — near-black `#0A0A0A` background, `#111111`
  surfaces, white primary buttons with black text, light-grey secondary
  text `#9CA3AF`, gold `#D4A017` reserved for the dotted globe and tiny
  dot accents. Inter (self-hosted variable font, latin subset, 49 KB
  woff2) for display and body; golden dotted-globe arc on the hero.
- Navigation: Ask, Systems, History, Activity — hash-routed
  (`#ask`, `#systems`, …), browser back works, ⌘K command palette.
  There is no Integrations view: GitHub is connected in the Fly.io
  dashboard, and `/api/integrations` returns generic status only — no
  account name, login or email — so the public site never shows whose
  accounts are connected.
- `npm run build` (tsc strict + Vite), `npm run lint` (oxlint),
  `npm run format` (prettier), `npm test:e2e` (Playwright), axe 0 violations
  on all four views.

## Run it locally

```bash
cd frontend && npm install && npm run build
cd .. && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
LOCAL_INDEX=true .venv/bin/python -m pytest tests/   # 46 tests, no live calls
LOCAL_INDEX=true .venv/bin/python -m uvicorn app.main:app --port 8080
```

With Pinecone configured (gateway or API key), set `PINECONE_INDEX_NAME`,
`PINECONE_NAMESPACE=voiceops` and `EMBEDDING_DIMENSION=1024`; the local
index is then ignored. `DATABASE_PATH` defaults to `./data/voiceops.db`.
`MONITORED_SITES_JSON` takes a JSON list of `{"name","url","kind"}` sites to
watch (default: none — the workspace starts empty).

## Deploy on a Fly.io Sprite

```bash
python3 bin/sprites.py create voiceledger-voiceops
python3 bin/sprite_ops.py patch voiceledger-voiceops '{"url_settings":{"auth":"public"}}'
# upload the code as a tarball (including frontend/dist), extract, install deps, then:
python3 bin/sprite_ops.py service-put voiceledger-voiceops http '{
  "process": {"shell": "sh sprite/start.sh", "cwd": "/home/sprite/voiceops",
              "env": {
    "BOX_GATEWAY_URL": "<per-connector gateway url>",
    "PINECONE_GATEWAY_URL": "<per-connector gateway url>",
    "PINECONE_INDEX_NAME": "voiceledger-1024",
    "PINECONE_NAMESPACE": "voiceops",
    "EMBEDDING_DIMENSION": "1024",
    "DEEPGRAM_GATEWAY_URL": "<per-connector gateway url>",
    "GITHUB_GATEWAY_URL": "<per-connector gateway url>",
    "DATABASE_PATH": "/home/sprite/voiceops/data/voiceops.db",
    "PORT": "8080"
  }},
  "endpoint": {"port": 8080, "protocol": "http"},
  "desired_state": "running", "restart": "always"
}'
```

Two Sprite facts that matter:

- **Service env goes under `process.env`.** A top-level `env` in the
  service definition is silently ignored — the process starts without it.
- **The Sprite name must start with `voiceledger`.** The Box, Pinecone,
  Deepgram and GitHub gateway connectors are scoped to sprites with that
  name prefix; a Sprite named `voiceops` gets
  `403: sprite name must start with 'voiceledger'` from the gateways. That
  is why the live Sprite is named `voiceledger-voiceops` (code lives at
  `/home/sprite/voiceops` on it).

Gateway URLs are per-connector Fly gateway URLs; the gateway holds the
API keys, so no secret is ever written to the Sprite.

## API

| Endpoint | Method | Description |
| --- | --- | --- |
| `/api/health` | GET | `{"status": "ok"}` |
| `/api/status` | GET | Service, retrieval mode, event count, GitHub status, monitored sites |
| `/api/integrations` | GET | Live GitHub / Box / Pinecone / Deepgram status — generic status only, no account names or emails |
| `/api/sync` | POST | Ingest ops events `{events: [...]}` |
| `/api/github/sync` | POST | Sync recent commits from the connected GitHub account |
| `/api/github/webhook` | POST | GitHub Action ingest: push payload → commit events. Bearer `VOICEOPS_INGEST_TOKEN` required; unset token → 503 |
| `/api/systems` | GET | Fresh health checks for all monitored sites |
| `/api/events` | GET | Latest synced events |
| `/api/events/{id}` | DELETE | Delete an event (it can never be cited again) |
| `/api/samples` | POST / DELETE | Load / remove the opt-in sample data |
| `/api/chat` | POST | Ask a question `{question, conversation_id?, input_type?, speak?}` |
| `/api/voice/transcribe` | POST | Audio bytes → transcript (Deepgram Nova-3) |
| `/api/voice/speak` | POST | Text → MP3 audio (Deepgram aura-2-thalia-en) |
| `/api/conversations` | GET | Conversation history |
| `/api/conversations/{id}` | DELETE | Delete a conversation |
| `/api/citations/{id}` | GET | The exact source event behind a citation |
| `/api/activity` | GET | Audit log |

## Limits

- Read-only by design. VoiceOps cannot deploy, restart or change any system.
- Health answers are only as fresh as the check that produced them; the
  check time is part of the citation.
- "What changed" answers cover events synced through the feed and the
  last 7 days (today's changes when asked about today). An event source
  that stops syncing is reported honestly as missing evidence, not filled in.
- One Sprite is one workspace. There are no shared accounts; each person
  runs their own Sprite with their own connectors.
