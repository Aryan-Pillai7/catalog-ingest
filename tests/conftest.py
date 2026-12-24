# Every test gets its own empty schema in your PostgreSQL, removed afterwards. Your catalog is never touched.

import os
import uuid

import pytest

from catalog_ingest import store


@pytest.fixture
def db(monkeypatch):
    schema = f"catalog_test_{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("CATALOG_SCHEMA", schema)
    connection = store.connect()
    yield connection
    connection.rollback()
    with connection, connection.cursor() as cursor:
        cursor.execute(f"DROP SCHEMA {schema} CASCADE")
    connection.close()


@pytest.fixture
def query(db):
    def run(sql, *values):
        with db, db.cursor() as cursor:
            cursor.execute(sql, values)
            return cursor.fetchall()

    return run


@pytest.fixture(autouse=True)
def no_webhook(monkeypatch):
    monkeypatch.delenv("ALERT_WEBHOOK", raising=False)
    os.chdir(os.path.dirname(os.path.dirname(__file__)))
