# dbconnect

Connectors to FRCDB (MySQL via pyodbc) and Trino (JDBC via jaydebeapi).

## Requirements

- Python 3.10+
- MySQL ODBC driver (for FRCDB)
- Java (JRE) and the Trino JDBC jar (for Trino)

## Install

```bash
pip install git+[https://github.com/andrievich465/dbconnect.git@v0.1.0](https://github.com/andrievich465/dbconnect.git@v0.1.0)
```

В Jupyter:

```python
%pip install git+[https://github.com/andrievich465/dbconnect.git@v0.1.0](https://github.com/andrievich465/dbconnect.git@v0.1.0)
```

## Development

```bash
git clone [https://github.com/andrievich465/dbconnect.git](https://github.com/andrievich465/dbconnect.git)
cd dbconnect
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Configure

    cp .env.example .env   # fill in the values

Variables: FRCDB_CONN_STR, TRINO_JDBC_URL, TRINO_USER, TRINO_PASSWORD,
TRINO_DRIVER_CLASS, TRINO_JDBC_DRIVER_PATH.

## Test

    python -m pytest -q
