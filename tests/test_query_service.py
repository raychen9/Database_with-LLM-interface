"""tests/test_query_service.py"""

import os
import sys
import sqlite3
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from schema_manager import SchemaManager, TableSchema, ColumnInfo
from query_service import QueryService
from sql_validator import ValidationResult


@pytest.fixture
def tmp_db(tmp_path):
    db = str(tmp_path / "test.db")
    # Seed a table
    mgr = SchemaManager(db)
    mgr.create_table(
        TableSchema(
            table_name="books",
            columns=[ColumnInfo("title", "TEXT"), ColumnInfo("year", "INTEGER")],
        )
    )
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO books (title, year) VALUES ('Dune', 1965);")
        conn.execute("INSERT INTO books (title, year) VALUES ('Foundation', 1951);")
        conn.commit()
    return db


@pytest.fixture
def service(tmp_db):
    mgr = SchemaManager(tmp_db)
    return QueryService(tmp_db, mgr)


@pytest.fixture
def service_with_llm(tmp_db):
    mgr = SchemaManager(tmp_db)
    mock_llm = MagicMock()
    return QueryService(tmp_db, mgr, llm_adapter=mock_llm), mock_llm


# --------------------------------------------------------------------------- #

class TestQueryRawSql:
    def test_valid_select_returns_rows(self, service):
        r = service.query_raw_sql("SELECT * FROM books;")
        assert r["success"] is True
        assert len(r["rows"]) == 2

    def test_columns_present(self, service):
        r = service.query_raw_sql("SELECT title FROM books;")
        assert "title" in r["columns"]

    def test_invalid_sql_returns_error(self, service):
        r = service.query_raw_sql("DROP TABLE books;")
        assert r["success"] is False
        assert r["error"]

    def test_unknown_table_returns_error(self, service):
        r = service.query_raw_sql("SELECT * FROM ghost;")
        assert r["success"] is False

    def test_where_clause(self, service):
        r = service.query_raw_sql("SELECT * FROM books WHERE year > 1960;")
        assert r["success"] is True
        assert len(r["rows"]) == 1
        assert r["rows"][0]["title"] == "Dune"


class TestQueryNaturalLanguage:
    def test_no_llm_returns_error(self, service):
        r = service.query_natural_language("show all books")
        assert r["success"] is False
        assert "LLM adapter" in r["error"]

    def test_llm_valid_sql_executed(self, service_with_llm):
        svc, mock_llm = service_with_llm
        mock_llm.translate.return_value = {
            "sql": "SELECT * FROM books;",
            "explanation": "Returns all books.",
            "raw": "",
        }
        r = svc.query_natural_language("show all books")
        assert r["success"] is True
        assert len(r["rows"]) == 2

    def test_llm_invalid_sql_blocked(self, service_with_llm):
        svc, mock_llm = service_with_llm
        mock_llm.translate.return_value = {
            "sql": "DROP TABLE books;",
            "explanation": "Deletes the books table.",
            "raw": "",
        }
        r = svc.query_natural_language("delete all books")
        assert r["success"] is False
        assert "invalid SQL" in r["error"].lower() or "LLM produced invalid" in r["error"]

    def test_llm_empty_sql_handled(self, service_with_llm):
        svc, mock_llm = service_with_llm
        mock_llm.translate.return_value = {"sql": "", "explanation": "", "raw": ""}
        r = svc.query_natural_language("???")
        assert r["success"] is False


class TestListTables:
    def test_returns_seeded_table(self, service):
        tables = service.list_tables()
        assert "books" in tables


class TestDescribeTable:
    def test_returns_schema(self, service):
        schema = service.describe_table("books")
        assert schema is not None
        col_names = [c.name for c in schema.columns]
        assert "title" in col_names

    def test_unknown_table_returns_none(self, service):
        assert service.describe_table("ghost") is None
