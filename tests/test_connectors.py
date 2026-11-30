"""Тесты dbconnect.connectors без реальных БД."""
import datetime as dt
import json
from pathlib import Path

import pytest

from dbconnect import connectors as c

ENV_NAMES = [
    "FRCDB_CONN_STR", "TRINO_JDBC_URL", "TRINO_USER", "TRINO_PASSWORD",
    "TRINO_DRIVER_CLASS", "TRINO_JDBC_DRIVER_PATH",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Чистое окружение и отключение чтения реального .env."""
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(c, "_ensure_env_loaded", lambda: None)


@pytest.fixture
def trino_env(monkeypatch):
    for name in ENV_NAMES[1:]:
        monkeypatch.setenv(name, f"value_of_{name}")


class FakeCursor:
    def __init__(self, rows, columns):
        self._rows = list(rows)
        self.description = None if columns is None else [(n, None) for n in columns]
        self.executed = None
        self.closed = False

    def execute(self, query):
        self.executed = query

    def fetchmany(self, size):
        batch, self._rows = self._rows[:size], self._rows[size:]
        return batch

    def close(self):
        self.closed = True


class FakeConn:
    def __init__(self, rows=(), columns=("a", "b")):
        self.cur = FakeCursor(rows, columns)
        self.closed = False

    def cursor(self):
        return self.cur

    def close(self):
        self.closed = True


# --- load_db_config ---
def test_frcdb_config_ok(monkeypatch):
    monkeypatch.setenv("FRCDB_CONN_STR", "DRIVER=x")
    assert c.load_db_config("FRCDB") == {"conn": "DRIVER=x"}


def test_frcdb_config_missing():
    with pytest.raises(RuntimeError, match="FRCDB_CONN_STR"):
        c.load_db_config("frcdb")


def test_trino_config_ok(trino_env):
    cfg = c.load_db_config("trino")
    assert set(cfg) == {"jdbc_url", "user", "password", "driver_class", "jdbc_driver_path"}
    assert cfg["user"] == "value_of_TRINO_USER"


@pytest.mark.parametrize("missing", ENV_NAMES[1:])
def test_trino_config_missing_each(trino_env, monkeypatch, missing):
    monkeypatch.delenv(missing)
    with pytest.raises(RuntimeError, match=missing):
        c.load_db_config("trino")


def test_unknown_target():
    with pytest.raises(ValueError, match="Unknown target"):
        c.load_db_config("oracle")


# --- _read_in_chunks ---
def test_read_in_chunks_concat_and_order():
    conn = FakeConn(rows=[(1, "x"), (2, "y"), (3, "z"), (4, "w"), (5, "v")])
    df = c._read_in_chunks("select 1", conn, chunksize=2)
    assert df.shape == (5, 2)
    assert df["a"].tolist() == [1, 2, 3, 4, 5]
    assert list(df.index) == list(range(5))
    assert conn.cur.closed


def test_read_in_chunks_empty_keeps_columns():
    df = c._read_in_chunks("select 1", FakeConn(rows=[]), chunksize=10)
    assert df.empty and list(df.columns) == ["a", "b"]


def test_read_in_chunks_bad_chunksize():
    with pytest.raises(ValueError):
        c._read_in_chunks("select 1", FakeConn(), chunksize=0)


def test_read_in_chunks_no_result_set():
    conn = FakeConn(columns=None)
    with pytest.raises(RuntimeError, match="no result set"):
        c._read_in_chunks("update t set a=1", conn, chunksize=10)
    assert conn.cur.closed


# --- run_query ---
def test_run_query_trino_closes_connection(trino_env, monkeypatch):
    conn = FakeConn(rows=[(1, 2.5)])
    seen = {}

    def fake_connect(cfg):
        seen["cfg"] = cfg
        return conn

    monkeypatch.setattr(c, "_connect_trino", fake_connect)
    df = c.run_query("select 1", target="TRINO")
    assert df.iloc[0].tolist() == [1, 2.5]
    assert conn.closed and conn.cur.executed == "select 1"
    assert seen["cfg"]["user"] == "value_of_TRINO_USER"


def test_run_query_frcdb_dispatch(monkeypatch):
    monkeypatch.setenv("FRCDB_CONN_STR", "DRIVER=x")
    conn = FakeConn(rows=[(1, 2)])
    monkeypatch.setattr(c, "_connect_frcdb", lambda cfg: conn)
    assert c.run_query("select 1", target="frcdb").shape == (1, 2)
    assert conn.closed


def test_run_query_closes_on_error(trino_env, monkeypatch):
    conn = FakeConn(columns=None)
    monkeypatch.setattr(c, "_connect_trino", lambda cfg: conn)
    with pytest.raises(RuntimeError):
        c.run_query("update t set a=1")
    assert conn.closed


def test_run_query_unknown_target():
    with pytest.raises(ValueError):
        c.run_query("select 1", target="oracle")


# --- dsql ---
def test_dsql():
    assert c.dsql("2024-01-01") == "'2024-01-01'"
    assert c.dsql(dt.date(2024, 1, 31)) == "'2024-01-31'"
    assert c.dsql("O'Brien") == "'O''Brien'"


# --- _find_package_root / _load_env ---
class FakeDist:
    def __init__(self, text):
        self._text = text

    def read_text(self, name):
        return self._text


def test_find_root_editable_with_cyrillic(monkeypatch):
    url = "file:///Users/me/%D0%90%D0%B7%D0%B1%D1%83%D0%BA%D0%B0/dbconnect_pkg"
    monkeypatch.setattr(c, "distribution", lambda n: FakeDist(json.dumps({"url": url})))
    assert c._find_package_root() == Path("/Users/me/Азбука/dbconnect_pkg")


def test_find_root_not_installed(monkeypatch):
    def raise_nf(name):
        raise c.PackageNotFoundError(name)

    monkeypatch.setattr(c, "distribution", raise_nf)
    assert c._find_package_root() is None


@pytest.mark.parametrize("text", [None, json.dumps({"url": "https://github.com/x/y.git"})])
def test_find_root_non_file(monkeypatch, text):
    monkeypatch.setattr(c, "distribution", lambda n: FakeDist(text))
    assert c._find_package_root() is None


def test_load_env_does_not_override(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("FRCDB_CONN_STR=from_file\n")
    monkeypatch.setenv("FRCDB_CONN_STR", "from_env")
    monkeypatch.setattr(c, "_find_package_root", lambda: tmp_path)
    c._load_env()
    assert c.os.environ["FRCDB_CONN_STR"] == "from_env"


def test_load_env_missing_file_is_ok(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "_find_package_root", lambda: tmp_path)
    c._load_env()
