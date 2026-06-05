# Architecture

This starter models comment moderation as a durable server-side pipeline.

```text
collect comments -> store raw comments -> classify -> review decision -> moderation action -> audit/health
```

## Core Tables

| Table | Purpose |
|---|---|
| `sources` | Catalog of comment sources such as Meta ads, organic posts, CSV imports, or custom integrations. |
| `collection_runs` | One row per collector invocation with counters and API telemetry fields. |
| `comments_raw` | Canonical comment store, unique by `(platform, ext_comment_id)`. |
| `classifier_runs` | One row per classifier invocation. |
| `comment_labels` | Current and historical classifier labels. |
| `review_queue` | Human or automated decision state. |
| `moderation_runs` | One row per moderation execution. |
| `moderation_actions` | Append-only audit log of hide/unhide/delete/flag attempts. |
| `error_events` | Structured operational errors. |

## Decision Flow

The default starter classifier is deterministic and intentionally simple. It writes:

- `harmful` comments into `review_queue` as `approved`
- all other labels only to `comment_labels`

The moderation command only acts on comments that are:

- labelled `harmful`
- not already hidden or deleted
- approved or marked `for_checking`
- not already confirmed by a real non-dry-run hide action

## Safety Model

The starter kit favors safe local validation over automatic enforcement.

- Dry-run moderation is the default.
- Real Meta writes require a custom adapter.
- Actions are append-only.
- Failed or skipped actions remain visible for audit.
- Current labels are tracked with `is_current`, while older labels remain in history.

## Production Extensions

Common production additions include:

- Meta Graph API collectors for ads and organic comments
- platform skip-state to reduce repeated scans
- LLM classifier adapter with a strict deterministic gate
- dashboard/API for review queue triage
- alerting from `error_events` and stale run checks
- token expiry checks
- rate-limit headroom capture from Meta response headers

Those additions should plug into the same tables rather than replacing the core schema.

## Dashboard API

The starter includes a generic FastAPI app in `comment_moderation.app`.

Read endpoints:

- `GET /api/summary`
- `GET /api/sources`
- `GET /api/labels`
- `GET /api/comments`
- `GET /api/runs/collection`
- `GET /api/runs/classifier`
- `GET /api/runs/moderation`
- `GET /api/review-queue`
- `GET /api/actions`
- `GET /api/errors`

Review endpoint:

- `PATCH /api/review-queue/{queue_id}`

The UI is a static dashboard served from `/`. It is intended for local operations and development. Add authentication, authorization, and CSRF protections before exposing review mutations in a hosted environment.
