from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .db import connect, dict_cursor


STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="Comment Moderation Dashboard API",
    version="0.1.0",
    description="Generic dashboard API for the comment moderation starter kit.",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ReviewDecision(BaseModel):
    status: Literal["approved", "rejected", "expired", "for_checking"]
    decided_by: str = Field(default="dashboard", max_length=100)
    decision_note: str = Field(default="", max_length=1000)


def _jsonable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _rows(cur) -> list[dict[str, Any]]:
    return [{key: _jsonable(value) for key, value in dict(row).items()} for row in cur.fetchall()]


def _one(cur) -> dict[str, Any]:
    row = cur.fetchone()
    if not row:
        return {}
    return {key: _jsonable(value) for key, value in dict(row).items()}


@app.get("/")
def dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/summary")
def summary() -> dict[str, Any]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                SELECT
                  (SELECT count(*) FROM comment_moderation.comments_raw) AS comments_total,
                  (SELECT count(*) FROM comment_moderation.comments_raw WHERE is_hidden) AS comments_hidden,
                  (SELECT count(*) FROM comment_moderation.comment_labels WHERE is_current) AS labels_current,
                  (SELECT count(*) FROM comment_moderation.comment_labels WHERE is_current AND label_class = 'harmful') AS labels_harmful,
                  (SELECT count(*) FROM comment_moderation.review_queue WHERE status = 'pending') AS review_pending,
                  (SELECT count(*) FROM comment_moderation.review_queue WHERE status = 'for_checking') AS review_for_checking,
                  (SELECT count(*) FROM comment_moderation.moderation_actions WHERE dry_run) AS dry_run_actions,
                  (SELECT count(*) FROM comment_moderation.moderation_actions WHERE dry_run = FALSE AND status = 'confirmed') AS confirmed_actions,
                  (SELECT count(*) FROM comment_moderation.error_events WHERE severity IN ('error', 'critical')) AS error_events
                """
            )
            return _one(cur)


@app.get("/api/sources")
def sources() -> list[dict[str, Any]]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                SELECT s.source_id, s.source_key, s.platform, s.source_type,
                       s.display_name, s.enabled, s.created_at,
                       count(c.comment_id) AS comments_total
                  FROM comment_moderation.sources s
                  LEFT JOIN comment_moderation.comments_raw c ON c.source_id = s.source_id
                 GROUP BY s.source_id
                 ORDER BY s.source_key
                """
            )
            return _rows(cur)


@app.get("/api/labels")
def label_breakdown() -> list[dict[str, Any]]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                SELECT coalesce(cl.label_class, 'unlabelled') AS label_class,
                       count(*) AS comments_total
                  FROM comment_moderation.comments_raw c
                  LEFT JOIN comment_moderation.comment_labels cl
                    ON cl.comment_id = c.comment_id
                   AND cl.is_current = TRUE
                 GROUP BY coalesce(cl.label_class, 'unlabelled')
                 ORDER BY comments_total DESC, label_class
                """
            )
            return _rows(cur)


@app.get("/api/comments")
def comments(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                SELECT c.comment_id, c.platform, s.source_key, c.ext_comment_id,
                       c.post_id, c.author_name, c.body, c.is_hidden, c.is_deleted,
                       c.collected_at, cl.label_class, cl.confidence
                  FROM comment_moderation.comments_raw c
                  JOIN comment_moderation.sources s ON s.source_id = c.source_id
                  LEFT JOIN comment_moderation.comment_labels cl
                    ON cl.comment_id = c.comment_id
                   AND cl.is_current = TRUE
                 ORDER BY c.collected_at DESC, c.comment_id DESC
                 LIMIT %s
                """,
                (limit,),
            )
            return _rows(cur)


@app.get("/api/runs/collection")
def collection_runs(limit: int = Query(default=20, ge=1, le=100)) -> list[dict[str, Any]]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                SELECT cr.run_id, s.source_key, cr.started_at, cr.finished_at, cr.status,
                       cr.comments_fetched, cr.comments_new, cr.comments_updated,
                       cr.comments_skipped, cr.api_calls_total, cr.rate_limit_hits,
                       cr.error_message
                  FROM comment_moderation.collection_runs cr
                  JOIN comment_moderation.sources s ON s.source_id = cr.source_id
                 ORDER BY cr.started_at DESC
                 LIMIT %s
                """,
                (limit,),
            )
            return _rows(cur)


@app.get("/api/runs/classifier")
def classifier_runs(limit: int = Query(default=20, ge=1, le=100)) -> list[dict[str, Any]]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                SELECT clf.classifier_run_id, s.source_key, clf.provider,
                       clf.started_at, clf.finished_at, clf.status,
                       clf.comments_selected, clf.comments_success,
                       clf.comments_failed, clf.parse_fail_count, clf.error_message
                  FROM comment_moderation.classifier_runs clf
                  LEFT JOIN comment_moderation.sources s ON s.source_id = clf.source_id
                 ORDER BY clf.started_at DESC
                 LIMIT %s
                """,
                (limit,),
            )
            return _rows(cur)


@app.get("/api/runs/moderation")
def moderation_runs(limit: int = Query(default=20, ge=1, le=100)) -> list[dict[str, Any]]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                SELECT mr.moderation_run_id, s.source_key, mr.trigger_type,
                       mr.started_at, mr.finished_at, mr.status,
                       mr.candidates, mr.sent, mr.confirmed, mr.failed,
                       mr.skipped, mr.error_message
                  FROM comment_moderation.moderation_runs mr
                  LEFT JOIN comment_moderation.sources s ON s.source_id = mr.source_id
                 ORDER BY mr.started_at DESC
                 LIMIT %s
                """,
                (limit,),
            )
            return _rows(cur)


@app.get("/api/review-queue")
def review_queue(
    status: Literal["pending", "approved", "rejected", "expired", "for_checking", "all"] = "all",
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    status_filter = "" if status == "all" else "WHERE rq.status = %s"
    params: list[Any] = []
    if status != "all":
        params.append(status)
    params.append(limit)

    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                f"""
                SELECT rq.queue_id, rq.status, rq.decision_source, rq.label_class,
                       rq.confidence, rq.created_at, rq.decided_at, rq.decided_by,
                       rq.decision_note, rq.expires_at, rq.recheck_at,
                       c.comment_id, c.platform, s.source_key, c.author_name,
                       c.body, c.is_hidden
                  FROM comment_moderation.review_queue rq
                  JOIN comment_moderation.comments_raw c ON c.comment_id = rq.comment_id
                  JOIN comment_moderation.sources s ON s.source_id = c.source_id
                  {status_filter}
                 ORDER BY rq.created_at DESC, rq.queue_id DESC
                 LIMIT %s
                """,
                params,
            )
            return _rows(cur)


@app.patch("/api/review-queue/{queue_id}")
def update_review_queue(queue_id: int, decision: ReviewDecision) -> dict[str, Any]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                UPDATE comment_moderation.review_queue
                   SET status = %s,
                       decided_at = now(),
                       decided_by = %s,
                       decision_note = %s
                 WHERE queue_id = %s
                 RETURNING queue_id, status, decided_at, decided_by, decision_note
                """,
                (decision.status, decision.decided_by, decision.decision_note, queue_id),
            )
            row = _one(cur)
            if not row:
                raise HTTPException(status_code=404, detail="Review queue item not found")
            return row


@app.get("/api/actions")
def actions(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                SELECT ma.action_id, ma.action_type, ma.triggered_by, ma.status,
                       ma.dry_run, ma.created_at, ma.executed_at, ma.error_message,
                       c.comment_id, c.platform, s.source_key, c.body
                  FROM comment_moderation.moderation_actions ma
                  JOIN comment_moderation.comments_raw c ON c.comment_id = ma.comment_id
                  JOIN comment_moderation.sources s ON s.source_id = c.source_id
                 ORDER BY ma.created_at DESC, ma.action_id DESC
                 LIMIT %s
                """,
                (limit,),
            )
            return _rows(cur)


@app.get("/api/errors")
def errors(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                SELECT ee.error_id, ee.error_code, ee.component, ee.severity,
                       s.source_key, ee.comment_id, ee.message, ee.detail, ee.created_at
                  FROM comment_moderation.error_events ee
                  LEFT JOIN comment_moderation.sources s ON s.source_id = ee.source_id
                 ORDER BY ee.created_at DESC, ee.error_id DESC
                 LIMIT %s
                """,
                (limit,),
            )
            return _rows(cur)
