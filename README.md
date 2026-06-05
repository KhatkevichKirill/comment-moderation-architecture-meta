# Comment Moderation Architecture for Meta

Starter kit for a server-side comment moderation pipeline for Facebook and Instagram comments.

The goal is to provide a small working baseline:

- durable Postgres state for comments, labels, decisions, actions, runs, and errors
- CSV demo collector that works without Meta credentials
- deterministic rule classifier for local validation
- dry-run moderation by default
- generic dashboard API and web interface
- adapter contracts for real Meta collection, moderation, and LLM classification

This repository is intentionally not a drop-in copy of a production system. It keeps the reusable architecture and removes product-specific tokens, provider-specific dashboards, Google Sheets exports, workflow wiring, and private prompts.

## Quick Start

```bash
cp .env.example .env
docker compose up -d postgres
python -m venv .venv
. .venv/bin/activate
pip install -e .

comment-moderation init-db
comment-moderation import-csv examples/demo_comments.csv
comment-moderation classify --limit 100
comment-moderation moderate --limit 100
comment-moderation health
comment-moderation serve
```

`moderate` is dry-run by default. It writes audit records but does not call Meta APIs.

Open `http://127.0.0.1:8000` after `comment-moderation serve`.

## What Works Out of The Box

The included demo flow imports comments from `examples/demo_comments.csv`, classifies them with transparent keyword rules, creates review queue rows for harmful comments, and records dry-run hide actions.

This is enough to validate:

- the database schema
- idempotent imports
- classifier run tracking
- current-label lifecycle
- moderation action audit trail
- basic health counters
- dashboard API and web UI

## What You Customize

Production use normally requires three adapters:

1. Collector adapter: fetch comments from Meta Graph API or another source.
2. Classifier adapter: replace or augment the default rule classifier with your LLM/policy stack.
3. Moderation adapter: execute hide/unhide actions against the platform API.

See [docs/adapters.md](docs/adapters.md).

For license tradeoffs, see [docs/licensing.md](docs/licensing.md).

## Repository Layout

```text
comment_moderation/       Python package and CLI
comment_moderation/app.py Dashboard API
comment_moderation/static Dashboard web UI
schema/postgres.sql       Idempotent Postgres schema
examples/demo_comments.csv Demo input data
n8n-workflows/            Sanitized legacy n8n workflow examples
docs/architecture.md      Architecture overview
docs/adapters.md          Extension contracts
docker-compose.yml        Local Postgres
```

## Safety Defaults

- Real moderation is not implemented in the starter kit.
- `comment-moderation moderate` always creates dry-run actions unless `--execute` is explicitly passed.
- `--execute` currently fails fast until you install a real moderation adapter.
- Every action is append-only and auditable.
- The dashboard has no authentication. Put it behind your own auth layer before exposing it outside localhost.

## License

MIT. See [LICENSE](LICENSE).

## Status

Public starter draft. Before promoting this as a reusable open-source module, add provider-specific adapters you are comfortable maintaining.
