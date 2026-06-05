CREATE SCHEMA IF NOT EXISTS comment_moderation;

CREATE TABLE IF NOT EXISTS comment_moderation.sources (
  source_id BIGSERIAL PRIMARY KEY,
  source_key TEXT NOT NULL UNIQUE,
  platform TEXT NOT NULL CHECK (platform IN ('fb', 'ig', 'other')),
  source_type TEXT NOT NULL CHECK (source_type IN ('ads', 'organic', 'demo', 'custom')),
  display_name TEXT NOT NULL,
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  config JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO comment_moderation.sources (source_key, platform, source_type, display_name)
VALUES ('demo_csv', 'other', 'demo', 'Demo CSV')
ON CONFLICT (source_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS comment_moderation.collection_runs (
  run_id BIGSERIAL PRIMARY KEY,
  source_id BIGINT NOT NULL REFERENCES comment_moderation.sources(source_id),
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ,
  status TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'complete', 'failed')),
  comments_fetched INTEGER NOT NULL DEFAULT 0,
  comments_new INTEGER NOT NULL DEFAULT 0,
  comments_updated INTEGER NOT NULL DEFAULT 0,
  comments_skipped INTEGER NOT NULL DEFAULT 0,
  api_calls_total INTEGER NOT NULL DEFAULT 0,
  api_calls_success INTEGER NOT NULL DEFAULT 0,
  api_calls_error INTEGER NOT NULL DEFAULT 0,
  api_retries INTEGER NOT NULL DEFAULT 0,
  rate_limit_hits INTEGER NOT NULL DEFAULT 0,
  error_message TEXT
);

CREATE INDEX IF NOT EXISTS collection_runs_source_started_idx
  ON comment_moderation.collection_runs (source_id, started_at DESC);

CREATE TABLE IF NOT EXISTS comment_moderation.comments_raw (
  comment_id BIGSERIAL PRIMARY KEY,
  platform TEXT NOT NULL CHECK (platform IN ('fb', 'ig', 'other')),
  ext_comment_id TEXT NOT NULL,
  source_id BIGINT NOT NULL REFERENCES comment_moderation.sources(source_id),
  run_id BIGINT REFERENCES comment_moderation.collection_runs(run_id),
  ad_id TEXT,
  post_id TEXT NOT NULL,
  author_id TEXT NOT NULL,
  author_name TEXT,
  body TEXT NOT NULL,
  is_hidden BOOLEAN NOT NULL DEFAULT FALSE,
  is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
  platform_created_at TIMESTAMPTZ,
  collected_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  CONSTRAINT comments_raw_platform_ext_id_uq UNIQUE (platform, ext_comment_id)
);

CREATE INDEX IF NOT EXISTS comments_raw_source_collected_idx
  ON comment_moderation.comments_raw (source_id, collected_at DESC);
CREATE INDEX IF NOT EXISTS comments_raw_post_id_idx
  ON comment_moderation.comments_raw (post_id);

CREATE TABLE IF NOT EXISTS comment_moderation.classifier_runs (
  classifier_run_id BIGSERIAL PRIMARY KEY,
  source_id BIGINT REFERENCES comment_moderation.sources(source_id),
  provider TEXT NOT NULL,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ,
  status TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'complete', 'failed')),
  comments_selected INTEGER NOT NULL DEFAULT 0,
  comments_success INTEGER NOT NULL DEFAULT 0,
  comments_failed INTEGER NOT NULL DEFAULT 0,
  parse_fail_count INTEGER NOT NULL DEFAULT 0,
  error_message TEXT
);

CREATE TABLE IF NOT EXISTS comment_moderation.comment_labels (
  label_id BIGSERIAL PRIMARY KEY,
  comment_id BIGINT NOT NULL REFERENCES comment_moderation.comments_raw(comment_id),
  classifier_run_id BIGINT REFERENCES comment_moderation.classifier_runs(classifier_run_id),
  label_class TEXT NOT NULL CHECK (label_class IN ('harmful', 'mild-negative', 'positive', 'neutral', 'question')),
  confidence DOUBLE PRECISION CHECK (confidence BETWEEN 0.0 AND 1.0),
  model_name TEXT NOT NULL,
  prompt_version TEXT,
  raw_response TEXT,
  is_current BOOLEAN NOT NULL DEFAULT TRUE,
  labeled_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS comment_labels_current_idx
  ON comment_moderation.comment_labels (comment_id)
  WHERE is_current = TRUE;

CREATE TABLE IF NOT EXISTS comment_moderation.review_queue (
  queue_id BIGSERIAL PRIMARY KEY,
  comment_id BIGINT NOT NULL REFERENCES comment_moderation.comments_raw(comment_id),
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'expired', 'for_checking')),
  decision_source TEXT NOT NULL DEFAULT 'rules' CHECK (decision_source IN ('rules', 'llm', 'human', 'import')),
  label_class TEXT,
  confidence DOUBLE PRECISION,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  decided_at TIMESTAMPTZ,
  decided_by TEXT,
  decision_note TEXT,
  expires_at TIMESTAMPTZ,
  recheck_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS review_queue_one_active_per_comment
  ON comment_moderation.review_queue (comment_id)
  WHERE status IN ('pending', 'for_checking');

CREATE INDEX IF NOT EXISTS review_queue_status_created_idx
  ON comment_moderation.review_queue (status, created_at DESC);

CREATE TABLE IF NOT EXISTS comment_moderation.moderation_runs (
  moderation_run_id BIGSERIAL PRIMARY KEY,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ,
  status TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'complete', 'failed')),
  trigger_type TEXT NOT NULL DEFAULT 'manual' CHECK (trigger_type IN ('cron', 'manual', 'retry_failed')),
  source_id BIGINT REFERENCES comment_moderation.sources(source_id),
  candidates INTEGER NOT NULL DEFAULT 0,
  sent INTEGER NOT NULL DEFAULT 0,
  confirmed INTEGER NOT NULL DEFAULT 0,
  failed INTEGER NOT NULL DEFAULT 0,
  skipped INTEGER NOT NULL DEFAULT 0,
  error_message TEXT
);

CREATE TABLE IF NOT EXISTS comment_moderation.moderation_actions (
  action_id BIGSERIAL PRIMARY KEY,
  comment_id BIGINT NOT NULL REFERENCES comment_moderation.comments_raw(comment_id),
  moderation_run_id BIGINT REFERENCES comment_moderation.moderation_runs(moderation_run_id),
  action_type TEXT NOT NULL CHECK (action_type IN ('hide', 'unhide', 'delete', 'flag')),
  triggered_by TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'confirmed', 'failed', 'skipped')),
  dry_run BOOLEAN NOT NULL DEFAULT TRUE,
  platform_response JSONB,
  error_message TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  executed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS moderation_actions_comment_id_idx
  ON comment_moderation.moderation_actions (comment_id, created_at DESC);
CREATE INDEX IF NOT EXISTS moderation_actions_status_idx
  ON comment_moderation.moderation_actions (status);

CREATE TABLE IF NOT EXISTS comment_moderation.error_events (
  error_id BIGSERIAL PRIMARY KEY,
  error_code TEXT NOT NULL,
  component TEXT NOT NULL,
  severity TEXT NOT NULL DEFAULT 'error' CHECK (severity IN ('warning', 'error', 'critical')),
  source_id BIGINT REFERENCES comment_moderation.sources(source_id),
  comment_id BIGINT REFERENCES comment_moderation.comments_raw(comment_id),
  message TEXT NOT NULL,
  detail JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE OR REPLACE VIEW comment_moderation.v_pipeline_health AS
SELECT
  s.source_key,
  s.display_name,
  cr.run_id,
  cr.started_at,
  cr.finished_at,
  cr.status AS run_status,
  cr.comments_fetched,
  cr.comments_new,
  cr.comments_updated,
  cr.comments_skipped,
  cr.error_message
FROM comment_moderation.collection_runs cr
JOIN comment_moderation.sources s ON s.source_id = cr.source_id
ORDER BY cr.started_at DESC;

CREATE OR REPLACE VIEW comment_moderation.v_counts_by_source_day AS
SELECT
  s.source_key,
  date_trunc('day', c.collected_at)::date AS day,
  count(*) AS total_comments,
  count(*) FILTER (WHERE c.is_hidden) AS hidden_count,
  count(*) FILTER (WHERE cl.label_class = 'harmful' AND cl.is_current) AS harmful_count
FROM comment_moderation.comments_raw c
JOIN comment_moderation.sources s ON s.source_id = c.source_id
LEFT JOIN comment_moderation.comment_labels cl ON cl.comment_id = c.comment_id AND cl.is_current
GROUP BY s.source_key, date_trunc('day', c.collected_at)::date
ORDER BY day DESC, s.source_key;
