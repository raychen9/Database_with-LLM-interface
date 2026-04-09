"""
schema_manager.py
-----------------
Responsible for understanding and managing the structure of the SQLite database.
Does NOT execute data queries, call the LLM, or handle user input.
"""

import sqlite3
import logging
from dataclasses import dataclass
from typing import Optional

logging.basicConfig(
    filename="error_log.txt",
    level=logging.ERROR,
    format="%(asctime)s [%(levelname)s] %(message)s",
)


@dataclass
class ColumnInfo:
    name: str
    dtype: str


@dataclass
class TableSchema:
    table_name: str
    columns: list[ColumnInfo]


PANDAS_TO_SQL: dict[str, str] = {
    "int64": "INTEGER",
    "int32": "INTEGER",
    "float64": "REAL",
    "float32": "REAL",
    "bool": "INTEGER",
    "object": "TEXT",
    "datetime64[ns]": "TEXT",
}


def pandas_dtype_to_sql(dtype_str: str) -> str:
    return PANDAS_TO_SQL.get(dtype_str, "TEXT")


class SchemaManager:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def list_tables(self) -> list[str]:
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;"
                )
                return [row[0] for row in cursor.fetchall()]
        except sqlite3.Error as exc:
            logging.error("list_tables failed: %s", exc)
            raise

    def get_schema(self, table_name: str) -> Optional[TableSchema]:
        if table_name not in self.list_tables():
            return None
        try:
            with self._connect() as conn:
                cursor = conn.execute(f"PRAGMA table_info({table_name});")
                rows = cursor.fetchall()
            columns = [
                ColumnInfo(name=row[1], dtype=row[2].upper() or "TEXT")
                for row in rows
                if row[1] != "id"
            ]
            return TableSchema(table_name=table_name, columns=columns)
        except sqlite3.Error as exc:
            logging.error("get_schema('%s') failed: %s", table_name, exc)
            raise

    def create_table(self, schema: TableSchema) -> None:
        if schema.table_name in self.list_tables():
            raise ValueError(f"Table '{schema.table_name}' already exists.")
        col_defs = ", ".join(
            f"{col.name} {col.dtype}" for col in schema.columns
        )
        ddl = (
            f"CREATE TABLE {schema.table_name} "
            f"(id INTEGER PRIMARY KEY AUTOINCREMENT, {col_defs});"
        )
        try:
            with self._connect() as conn:
                conn.execute(ddl)
                conn.commit()
        except sqlite3.Error as exc:
            logging.error("create_table('%s') failed: %s", schema.table_name, exc)
            raise

    def drop_table(self, table_name: str) -> None:
        try:
            with self._connect() as conn:
                conn.execute(f"DROP TABLE IF EXISTS {table_name};")
                conn.commit()
        except sqlite3.Error as exc:
            logging.error("drop_table('%s') failed: %s", table_name, exc)
            raise

    def schemas_match(self, incoming: TableSchema, existing: TableSchema) -> bool:
        def normalise(cols):
            return [(c.name.lower(), c.dtype.upper()) for c in cols]
        return normalise(incoming.columns) == normalise(existing.columns)

    def infer_schema_from_dataframe(self, table_name: str, df) -> TableSchema:
        columns = [
            ColumnInfo(name=col, dtype=pandas_dtype_to_sql(str(df[col].dtype)))
            for col in df.columns
        ]
        return TableSchema(table_name=table_name, columns=columns)