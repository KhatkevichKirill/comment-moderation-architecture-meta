from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    database_url: str
    schema: str = "comment_moderation"
    classifier_webhook_url: str = ""
    classifier_batch_timeout: int = 30


def get_settings() -> Settings:
    return Settings(
        database_url=os.environ.get(
            "DATABASE_URL",
            "postgresql://comment_moderation:comment_moderation@localhost:5432/comment_moderation",
        ),
        schema=os.environ.get("COMMENT_MODERATION_SCHEMA", "comment_moderation"),
        classifier_webhook_url=os.environ.get("CLASSIFIER_WEBHOOK_URL", ""),
        classifier_batch_timeout=int(os.environ.get("CLASSIFIER_BATCH_TIMEOUT", "30")),
    )
