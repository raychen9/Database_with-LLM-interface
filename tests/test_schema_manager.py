"""tests/test_schema_manager.py"""

import sqlite3
import tempfile
import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from schema_manager import SchemaManager, TableSchema, ColumnInfo, pandas_dtype_to_sql


@pytest.fixture
def tmp_db(tmp_path):
    return str(tmp_path / "test.db")


@pytest.fixture
def manager(tmp_db):
    return SchemaManager(tmp_db)


@pytest.fixture
def manager_with_table(manager):
    schema = TableSchema(
        table_name="users",
        columns=[
            ColumnInfo("name", "TEXT"),
            ColumnInfo("age", "INTEGER"),
        ],
    )
    manager.create_table(schema)
    return manager


# --------------------------------------------------------------------------- #

class TestListTables:
    def test_empty_database(self, manager):
        assert manager.list_tables() == []

    def test_returns_created_table(self, manager_with_table):
        assert "users" in manager_with_table.list_tables()


class TestGetSchema:
    def test_nonexistent_table_returns_none(self, manager):
        assert manager.get_schema("ghost") is None

    def test_returns_correct_columns(self, manager_with_table):
        schema = manager_with_table.get_schema("users")
        assert schema is not None
        col_names = [c.name for c in schema.columns]
        assert "name" in col_names
        assert "age" in col_names

    def test_id_column_excluded(self, manager_with_table):
        schema = manager_with_table.get_schema("users")
        col_names = [c.name for c in schema.columns]
        assert "id" not in col_names


class TestCreateTable:
    def test_creates_table_with_pk(self, manager):
        schema = TableSchema(
            table_name="items",
            columns=[ColumnInfo("label", "TEXT")],
        )
        manager.create_table(schema)
        assert "items" in manager.list_tables()

        # Verify 'id' PK was added
        with sqlite3.connect(manager.db_path) as conn:
            cursor = conn.execute("PRAGMA table_info(items);")
            cols = {row[1]: row[5] for row in cursor.fetchall()}  # name: pk
        assert cols.get("id") == 1  # pk flag = 1

    def test_raises_if_table_exists(self, manager_with_table):
        duplicate = TableSchema(
            table_name="users",
            columns=[ColumnInfo("email", "TEXT")],
        )
        with pytest.raises(ValueError, match="already exists"):
            manager_with_table.create_table(duplicate)


class TestDropTable:
    def test_drops_existing_table(self, manager_with_table):
        manager_with_table.drop_table("users")
        assert "users" not in manager_with_table.list_tables()

    def test_drop_nonexistent_table_is_safe(self, manager):
        manager.drop_table("ghost")  # should not raise


class TestSchemasMatch:
    def make_schema(self, name, cols):
        return TableSchema(
            table_name=name,
            columns=[ColumnInfo(n, t) for n, t in cols],
        )

    def test_identical_schemas_match(self, manager):
        a = self.make_schema("t", [("x", "TEXT"), ("y", "INTEGER")])
        b = self.make_schema("t", [("x", "TEXT"), ("y", "INTEGER")])
        assert manager.schemas_match(a, b) is True

    def test_different_types_no_match(self, manager):
        a = self.make_schema("t", [("x", "TEXT")])
        b = self.make_schema("t", [("x", "INTEGER")])
        assert manager.schemas_match(a, b) is False

    def test_different_columns_no_match(self, manager):
        a = self.make_schema("t", [("x", "TEXT")])
        b = self.make_schema("t", [("y", "TEXT")])
        assert manager.schemas_match(a, b) is False

    def test_case_insensitive_names(self, manager):
        a = self.make_schema("t", [("Name", "TEXT")])
        b = self.make_schema("t", [("name", "TEXT")])
        assert manager.schemas_match(a, b) is True


class TestInferSchemaFromDataframe:
    def test_infers_types(self, manager):
        import pandas as pd
        df = pd.DataFrame({"name": ["Alice"], "score": [9.5], "rank": [1]})
        schema = manager.infer_schema_from_dataframe("test", df)
        type_map = {c.name: c.dtype for c in schema.columns}
        assert type_map["name"] == "TEXT"
        assert type_map["score"] == "REAL"
        assert type_map["rank"] == "INTEGER"


class TestPandasDtypeToSql:
    def test_known_types(self):
        assert pandas_dtype_to_sql("int64") == "INTEGER"
        assert pandas_dtype_to_sql("float64") == "REAL"
        assert pandas_dtype_to_sql("object") == "TEXT"

    def test_unknown_defaults_to_text(self):
        assert pandas_dtype_to_sql("unknown_type") == "TEXT"
