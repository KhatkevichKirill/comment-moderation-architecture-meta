from __future__ import annotations

from pathlib import Path
from typing import Iterable

import psycopg2
import psycopg2.extras

from .config import get_settings


def connect():
    return psycopg2.connect(get_settings().database_url)


def dict_cursor(conn):
    return conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)


def execute_sql_file(path: Path) -> None:
    sql = path.read_text(encoding="utf-8")
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)


def fetch_rows(sql: str, params: Iterable | None = None) -> list[dict]:
    with connect() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())
