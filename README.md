# dbconnect

Connectors to FRCDB (MySQL via pyodbc) and Trino (JDBC via jaydebeapi).

## Requirements

- Python 3.10+
- MySQL ODBC driver (for FRCDB)
- Java (JRE) and the Trino JDBC jar (for Trino)

## Install

    pip install -e ".[dev]"

## Configure

    cp .env.example .env   # fill in the values

Variables: FRCDB_CONN_STR, TRINO_JDBC_URL, TRINO_USER, TRINO_PASSWORD,
TRINO_DRIVER_CLASS, TRINO_JDBC_DRIVER_PATH.

## Test

    python -m pytest -q
