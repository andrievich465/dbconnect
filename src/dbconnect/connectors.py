"""Коннекторы к FRCDB (MySQL через pyodbc) и Trino (JDBC через jaydebeapi)."""
from __future__ import annotations

import json
import logging
import os
from contextlib import closing
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from typing import Any
from urllib.request import url2pathname

import pandas as pd
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

_TRINO_ENV = {
    "jdbc_url": "TRINO_JDBC_URL",
    "user": "TRINO_USER",
    "password": "TRINO_PASSWORD",
    "driver_class": "TRINO_DRIVER_CLASS",
    "jdbc_driver_path": "TRINO_JDBC_DRIVER_PATH",
}


def _find_package_root() -> Path | None:
    """Находит корень проекта по метаданным editable-установки (direct_url.json)."""
    try:
        dist = distribution("dbconnect")
    except PackageNotFoundError:
        return None

    text = dist.read_text("direct_url.json")
    if not text:
        return None

    url = json.loads(text).get("url", "")
    if url.startswith("file://"):
        return Path(url2pathname(url[len("file://"):]))
    return None


def _load_env() -> None:
    """Загружает .env из корня пакета. Уже заданные переменные среды не перезаписывает."""
    root = _find_package_root()
    if root is None:
        logger.warning("Cannot determine dbconnect root from package metadata")
        return

    env_path = root / ".env"
    if env_path.exists():
        load_dotenv(env_path, override=False)
        logger.info("Loaded .env from: %s", env_path)
    else:
        logger.warning(".env not found at: %s", env_path)


@lru_cache(maxsize=1)
def _ensure_env_loaded() -> None:
    """Однократная ленивая загрузка .env (вместо побочного эффекта при импорте)."""
    _load_env()


def _normalize_target(target: str) -> str:
    target = target.strip().lower()
    if target not in ("frcdb", "trino"):
        raise ValueError(f"Unknown target '{target}'. Use 'frcdb' or 'trino'.")
    return target


def load_db_config(target: str) -> dict[str, str]:
    """Читает конфиг из переменных окружения (FRCDB_* или TRINO_*)."""
    _ensure_env_loaded()
    target = _normalize_target(target)

    if target == "frcdb":
        conn_str = os.getenv("FRCDB_CONN_STR")
        if not conn_str:
            raise RuntimeError("FRCDB_CONN_STR not set in environment")
        return {"conn": conn_str}

    cfg: dict[str, str] = {}
    for key, env_var in _TRINO_ENV.items():
        val = os.getenv(env_var)
        if not val:
            raise RuntimeError(f"{env_var} not set in environment")
        cfg[key] = val
    return cfg


def _connect_frcdb(cfg: dict[str, str]) -> Any:
    import pyodbc  # ленивый импорт: нужен только для FRCDB

    return pyodbc.connect(cfg["conn"])


def _connect_trino(cfg: dict[str, str]) -> Any:
    import jaydebeapi  # ленивый импорт: нужны Java и JDBC-драйвер

    return jaydebeapi.connect(
        cfg["driver_class"],
        cfg["jdbc_url"],
        {"user": cfg["user"], "password": cfg["password"]},
        cfg["jdbc_driver_path"],
    )


def _open_connection(target: str, cfg: dict[str, str]) -> Any:
    if target == "frcdb":
        return _connect_frcdb(cfg)
    return _connect_trino(cfg)


def _read_in_chunks(query: str, conn: Any, chunksize: int) -> pd.DataFrame:
    """Читает результат через DB-API курсор и собирает в один DataFrame."""
    if chunksize <= 0:
        raise ValueError("chunksize must be positive")

    cursor = conn.cursor()
    try:
        cursor.execute(query)
        if cursor.description is None:
            raise RuntimeError("Query returned no result set")
        columns = [d[0] for d in cursor.description]

        frames = []
        while True:
            rows = cursor.fetchmany(chunksize)
            if not rows:
                break
            frames.append(
                pd.DataFrame.from_records(
                    [tuple(r) for r in rows], columns=columns, coerce_float=True
                )
            )
    finally:
        cursor.close()

    if not frames:
        return pd.DataFrame(columns=columns)
    return pd.concat(frames, ignore_index=True)


def run_query(query: str, target: str = "trino", chunksize: int = 10000) -> pd.DataFrame:
    """Выполняет SQL в выбранной БД и возвращает DataFrame."""
    target = _normalize_target(target)
    cfg = load_db_config(target)
    with closing(_open_connection(target, cfg)) as conn:
        return _read_in_chunks(query, conn, chunksize)


def dsql(d: Any) -> str:
    """Оборачивает значение (например, дату) в SQL-литерал с экранированием кавычек."""
    return "'" + str(d).replace("'", "''") + "'"