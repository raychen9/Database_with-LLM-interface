"""tests/test_llm_adapter.py"""

import os
import sys
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from schema_manager import SchemaManager, TableSchema, ColumnInfo


@pytest.fixture
def tmp_db(tmp_path):
    db = str(tmp_path / "test.db")
    mgr = SchemaManager(db)
    mgr.create_table(
        TableSchema(
            table_name="sales",
            columns=[
                ColumnInfo("product", "TEXT"),
                ColumnInfo("amount", "REAL"),
            ],
        )
    )
    return db, mgr


def make_adapter(tmp_db_tuple):
    db, mgr = tmp_db_tuple
    with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as mock_cls:
            from llm_adapter import LLMAdapter
            adapter = LLMAdapter(mgr)
            adapter.client = mock_cls.return_value
            return adapter


class TestTranslate:
    def _mock_response(self, adapter, text: str):
        msg = MagicMock()
        msg.content = [MagicMock(text=text)]
        adapter.client.messages.create.return_value = msg

    def test_returns_sql_and_explanation(self, tmp_db):
        adapter = make_adapter(tmp_db)
        self._mock_response(
            adapter,
            "SQL_QUERY:\nSELECT * FROM sales;\n\nEXPLANATION:\nReturns all sales.",
        )
        result = adapter.translate("show all sales")
        assert result["sql"] == "SELECT * FROM sales;"
        assert "Returns all sales" in result["explanation"]

    def test_strips_markdown_fences(self, tmp_db):
        adapter = make_adapter(tmp_db)
        self._mock_response(
            adapter,
            "SQL_QUERY:\n```sql\nSELECT * FROM sales;\n```\n\nEXPLANATION:\nAll rows.",
        )
        result = adapter.translate("show me everything")
        assert "```" not in result["sql"]
        assert result["sql"] == "SELECT * FROM sales;"

    def test_empty_database_returns_no_sql(self, tmp_path):
        db = str(tmp_path / "empty.db")
        mgr = SchemaManager(db)
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
            with patch("anthropic.Anthropic"):
                from llm_adapter import LLMAdapter
                adapter = LLMAdapter(mgr)
        result = adapter.translate("anything")
        assert result["sql"] == ""
        assert "No tables" in result["explanation"]

    def test_malformed_response_returns_empty_sql(self, tmp_db):
        adapter = make_adapter(tmp_db)
        self._mock_response(adapter, "I don't know how to answer that.")
        result = adapter.translate("who is president?")
        assert result["sql"] == ""

    def test_missing_api_key_raises(self, tmp_db):
        _, mgr = tmp_db
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        with patch.dict(os.environ, env, clear=True):
            from llm_adapter import LLMAdapter
            with pytest.raises(EnvironmentError, match="ANTHROPIC_API_KEY"):
                LLMAdapter(mgr)
