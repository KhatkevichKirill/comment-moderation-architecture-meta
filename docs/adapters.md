# Adapter Contracts

The starter kit has one local working path: CSV import, rule classification, and dry-run moderation. Production systems should add adapters at the boundaries below.

## Collector Adapter

A collector adapter fetches comments and upserts them into `comments_raw`.

Minimum normalized comment shape:

```json
{
  "platform": "fb",
  "ext_comment_id": "123456789",
  "post_id": "987654321",
  "ad_id": "optional",
  "author_id": "user-or-page-id",
  "author_name": "Display Name",
  "body": "Comment text",
  "is_hidden": false,
  "is_deleted": false,
  "platform_created_at": "2026-01-01T00:00:00Z",
  "raw_payload": {}
}
```

Collector requirements:

- create a `collection_runs` row at start
- update terminal status and counters at finish
- never silently skip missing credentials
- write structured failures into `error_events`
- preserve raw payloads for replay/debugging

## Classifier Adapter

Classifier adapters should return exactly one result per input comment.

Allowed labels:

```text
harmful | mild-negative | positive | neutral | question
```

Recommended response shape:

```json
{
  "comment_id": 42,
  "label": "harmful",
  "confidence": 0.94,
  "model_name": "provider-model",
  "prompt_version": "policy-v1",
  "raw_response": "{}"
}
```

Classifier requirements:

- validate labels before writing
- supersede prior current labels by setting `is_current = false`
- keep historical labels for audit
- write parse/provider failures into `error_events`
- define how `harmful` comments enter `review_queue`

For real deployments, use a deterministic high-precision gate before the LLM. Let the LLM handle recall and nuance, not basic obvious policy violations.

## Moderation Adapter

A moderation adapter executes a platform action for a row from `moderation_actions`.

Supported action types:

```text
hide | unhide | delete | flag
```

Adapter requirements:

- dry-run must be available
- record `pending -> sent -> confirmed|failed|skipped`
- classify transient and permanent failures
- use idempotency gates so repeated runs do not double-send actions
- store the platform response or error message

For Meta:

- Facebook comment hide is usually `POST /{comment-id}` with `is_hidden=true`
- Instagram comment hide is usually `POST /{comment-id}` with `hide=true`
- page access tokens are required for moderation writes

Confirm exact Graph API behavior against Meta's current docs before enabling writes.
