from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .classifier import ALLOWED_LABELS, CommentInput, RuleClassifier


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA = ROOT / "schema" / "postgres.sql"


def _db():
    from .db import connect, dict_cursor, execute_sql_file, fetch_rows

    return connect, dict_cursor, execute_sql_file, fetch_rows


def cmd_init_db(args: argparse.Namespace) -> None:
    _, _, execute_sql_file, _ = _db()
    execute_sql_file(Path(args.schema))
    print(f"Applied schema: {args.schema}")


def _source_id(cur, source_key: str) -> int:
    cur.execute(
        "SELECT source_id FROM comment_moderation.sources WHERE source_key = %s",
        (source_key,),
    )
    row = cur.fetchone()
    if not row:
        raise SystemExit(f"Unknown source_key: {source_key!r}. Add it to comment_moderation.sources first.")
    return int(row["source_id"])


def cmd_import_csv(args: argparse.Namespace) -> None:
    connect, dict_cursor, _, _ = _db()
    path = Path(args.path)
    inserted = updated = skipped = 0

    with connect() as conn:
        with dict_cursor(conn) as cur:
            source_id = _source_id(cur, args.source_key)
            cur.execute(
                """
                INSERT INTO comment_moderation.collection_runs (source_id)
                VALUES (%s)
                RETURNING run_id
                """,
                (source_id,),
            )
            run_id = int(cur.fetchone()["run_id"])

            with path.open(newline="", encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    body = (row.get("body") or "").strip()
                    ext_comment_id = (row.get("ext_comment_id") or "").strip()
                    post_id = (row.get("post_id") or "").strip()
                    author_id = (row.get("author_id") or "").strip()
                    if not body or not ext_comment_id or not post_id or not author_id:
                        skipped += 1
                        continue

                    cur.execute(
                        """
                        INSERT INTO comment_moderation.comments_raw
                          (platform, ext_comment_id, source_id, run_id, post_id, author_id,
                           author_name, body, is_hidden, platform_created_at, raw_payload)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NULLIF(%s, '')::timestamptz, %s)
                        ON CONFLICT (platform, ext_comment_id) DO UPDATE
                           SET body = EXCLUDED.body,
                               author_name = EXCLUDED.author_name,
                               is_hidden = EXCLUDED.is_hidden,
                               updated_at = now(),
                               raw_payload = EXCLUDED.raw_payload
                        RETURNING (xmax = 0) AS inserted
                        """,
                        (
                            row.get("platform") or "other",
                            ext_comment_id,
                            source_id,
                            run_id,
                            post_id,
                            author_id,
                            row.get("author_name") or "",
                            body,
                            str(row.get("is_hidden", "false")).lower() == "true",
                            row.get("created_at") or "",
                            json.dumps(row),
                        ),
                    )
                    if cur.fetchone()["inserted"]:
                        inserted += 1
                    else:
                        updated += 1

            cur.execute(
                """
                UPDATE comment_moderation.collection_runs
                   SET status = 'complete',
                       finished_at = now(),
                       comments_fetched = %s,
                       comments_new = %s,
                       comments_updated = %s,
                       comments_skipped = %s
                 WHERE run_id = %s
                """,
                (inserted + updated + skipped, inserted, updated, skipped, run_id),
            )

    print(f"Imported {path}: inserted={inserted} updated={updated} skipped={skipped}")


def _start_classifier_run(cur, provider: str, source_id: int | None) -> int:
    cur.execute(
        """
        INSERT INTO comment_moderation.classifier_runs (provider, source_id)
        VALUES (%s, %s)
        RETURNING classifier_run_id
        """,
        (provider, source_id),
    )
    return int(cur.fetchone()["classifier_run_id"])


def cmd_classify(args: argparse.Namespace) -> None:
    connect, dict_cursor, _, _ = _db()
    classifier = RuleClassifier()
    success = failed = parse_fail = 0

    with connect() as conn:
        with dict_cursor(conn) as cur:
            source_id = _source_id(cur, args.source_key) if args.source_key else None
            classifier_run_id = _start_classifier_run(cur, "rules", source_id)

            source_filter = "AND cr.source_id = %s" if source_id else ""
            params: list[object] = []
            if source_id:
                params.append(source_id)
            params.append(args.limit)

            cur.execute(
                f"""
                SELECT cr.comment_id, cr.body, cr.platform, cr.ext_comment_id, s.source_key
                  FROM comment_moderation.comments_raw cr
                  JOIN comment_moderation.sources s ON s.source_id = cr.source_id
                 WHERE cr.is_deleted = FALSE
                   AND NOT EXISTS (
                       SELECT 1
                         FROM comment_moderation.comment_labels cl
                        WHERE cl.comment_id = cr.comment_id
                          AND cl.is_current = TRUE
                   )
                   {source_filter}
                 ORDER BY cr.comment_id
                 LIMIT %s
                """,
                params,
            )
            rows = list(cur.fetchall())
            comments = [
                CommentInput(
                    comment_id=int(row["comment_id"]),
                    body=row["body"],
                    platform=row["platform"],
                    source_key=row["source_key"],
                    ext_comment_id=row["ext_comment_id"],
                )
                for row in rows
            ]

            for result in classifier.classify_batch(comments):
                if result.label not in ALLOWED_LABELS:
                    parse_fail += 1
                    continue
                try:
                    cur.execute(
                        """
                        UPDATE comment_moderation.comment_labels
                           SET is_current = FALSE
                         WHERE comment_id = %s AND is_current = TRUE
                        """,
                        (result.comment_id,),
                    )
                    cur.execute(
                        """
                        INSERT INTO comment_moderation.comment_labels
                          (comment_id, classifier_run_id, label_class, confidence,
                           model_name, prompt_version, raw_response, is_current)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
                        """,
                        (
                            result.comment_id,
                            classifier_run_id,
                            result.label,
                            result.confidence,
                            result.model_name,
                            result.prompt_version,
                            result.raw_response,
                        ),
                    )
                    if result.label == "harmful":
                        cur.execute(
                            """
                            INSERT INTO comment_moderation.review_queue
                              (comment_id, status, decision_source, label_class,
                               confidence, decided_at, decided_by)
                            VALUES (%s, 'approved', 'rules', %s, %s, now(), 'rules-v1')
                            ON CONFLICT DO NOTHING
                            """,
                            (result.comment_id, result.label, result.confidence),
                        )
                    success += 1
                except Exception:
                    failed += 1
                    raise

            cur.execute(
                """
                UPDATE comment_moderation.classifier_runs
                   SET status = 'complete',
                       finished_at = now(),
                       comments_selected = %s,
                       comments_success = %s,
                       comments_failed = %s,
                       parse_fail_count = %s
                 WHERE classifier_run_id = %s
                """,
                (len(rows), success, failed, parse_fail, classifier_run_id),
            )

    print(
        "Classified comments: "
        f"selected={len(rows)} success={success} failed={failed} parse_fail={parse_fail}"
    )


def cmd_moderate(args: argparse.Namespace) -> None:
    connect, dict_cursor, _, _ = _db()
    if args.execute:
        raise SystemExit(
            "--execute requires a real moderation adapter. The starter kit only supports dry-run actions."
        )

    with connect() as conn:
        with dict_cursor(conn) as cur:
            source_id = _source_id(cur, args.source_key) if args.source_key else None
            cur.execute(
                """
                INSERT INTO comment_moderation.moderation_runs (trigger_type, source_id)
                VALUES (%s, %s)
                RETURNING moderation_run_id
                """,
                (args.trigger_type, source_id),
            )
            moderation_run_id = int(cur.fetchone()["moderation_run_id"])

            source_filter = "AND c.source_id = %s" if source_id else ""
            params: list[object] = []
            if source_id:
                params.append(source_id)
            params.append(args.limit)

            cur.execute(
                f"""
                SELECT c.comment_id
                  FROM comment_moderation.comments_raw c
                  JOIN comment_moderation.comment_labels cl
                    ON cl.comment_id = c.comment_id
                   AND cl.is_current = TRUE
                   AND cl.label_class = 'harmful'
                  JOIN comment_moderation.review_queue rq
                    ON rq.comment_id = c.comment_id
                   AND rq.status IN ('approved', 'for_checking')
                 WHERE c.is_hidden = FALSE
                   AND c.is_deleted = FALSE
                   AND NOT EXISTS (
                       SELECT 1
                         FROM comment_moderation.moderation_actions ma
                        WHERE ma.comment_id = c.comment_id
                          AND ma.action_type = 'hide'
                          AND ma.dry_run = FALSE
                          AND ma.status IN ('pending', 'sent', 'confirmed')
                   )
                   {source_filter}
                 ORDER BY c.comment_id
                 LIMIT %s
                """,
                params,
            )
            candidates = list(cur.fetchall())

            for row in candidates:
                cur.execute(
                    """
                    INSERT INTO comment_moderation.moderation_actions
                      (comment_id, moderation_run_id, action_type, triggered_by,
                       status, dry_run, platform_response, executed_at)
                    VALUES (%s, %s, 'hide', 'rules', 'skipped', TRUE, %s, now())
                    """,
                    (
                        row["comment_id"],
                        moderation_run_id,
                        json.dumps({"dry_run": True, "reason": "starter-kit"}),
                    ),
                )

            cur.execute(
                """
                UPDATE comment_moderation.moderation_runs
                   SET status = 'complete',
                       finished_at = now(),
                       candidates = %s,
                       skipped = %s
                 WHERE moderation_run_id = %s
                """,
                (len(candidates), len(candidates), moderation_run_id),
            )

    print(f"Dry-run moderation complete: candidates={len(candidates)} actions={len(candidates)}")


def cmd_health(_: argparse.Namespace) -> None:
    _, _, _, fetch_rows = _db()
    rows = fetch_rows(
        """
        SELECT
          (SELECT count(*) FROM comment_moderation.comments_raw) AS comments,
          (SELECT count(*) FROM comment_moderation.comment_labels WHERE is_current) AS current_labels,
          (SELECT count(*) FROM comment_moderation.review_queue WHERE status = 'pending') AS pending_review,
          (SELECT count(*) FROM comment_moderation.moderation_actions) AS actions,
          (SELECT count(*) FROM comment_moderation.error_events WHERE severity IN ('error', 'critical')) AS errors
        """
    )
    print(json.dumps(rows[0], default=str, indent=2))


def cmd_serve(args: argparse.Namespace) -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise SystemExit("Dashboard server requires uvicorn. Run: pip install -e .") from exc

    uvicorn.run(
        "comment_moderation.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="comment-moderation")
    sub = parser.add_subparsers(dest="command", required=True)

    init_db = sub.add_parser("init-db", help="Apply the Postgres schema.")
    init_db.add_argument("--schema", default=str(DEFAULT_SCHEMA))
    init_db.set_defaults(func=cmd_init_db)

    import_csv = sub.add_parser("import-csv", help="Import comments from a CSV file.")
    import_csv.add_argument("path")
    import_csv.add_argument("--source-key", default="demo_csv")
    import_csv.set_defaults(func=cmd_import_csv)

    classify = sub.add_parser("classify", help="Classify unlabelled comments.")
    classify.add_argument("--source-key", default=None)
    classify.add_argument("--limit", type=int, default=500)
    classify.set_defaults(func=cmd_classify)

    moderate = sub.add_parser("moderate", help="Create dry-run moderation actions.")
    moderate.add_argument("--source-key", default=None)
    moderate.add_argument("--limit", type=int, default=100)
    moderate.add_argument("--trigger-type", default="manual", choices=["cron", "manual", "retry_failed"])
    moderate.add_argument("--execute", action="store_true")
    moderate.set_defaults(func=cmd_moderate)

    health = sub.add_parser("health", help="Print basic pipeline counters.")
    health.set_defaults(func=cmd_health)

    serve = sub.add_parser("serve", help="Run the dashboard API and web UI.")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    serve.set_defaults(func=cmd_serve)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
