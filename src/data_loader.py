"""
data_loader.py
--------------
Responsible for reading CSV files and inserting data into SQLite.
Does NOT use df.to_sql() — schema creation and insertion are done manually.
"""

import sqlite3
import logging
from pathlib import Path

import pandas as pd

from schema_manager import SchemaManager, TableSchema

logger = logging.getLogger(__name__)


class DataLoader:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self.schema_manager = SchemaManager(db_path)

    def load_csv(self, csv_path: str, table_name: str, on_conflict: str = "ask") -> dict:
        path = Path(csv_path)
        if not path.exists():
            raise FileNotFoundError(f"CSV file not found: {csv_path}")

        df = self._read_csv(path)
        if df.empty:
            return {"rows_inserted": 0, "table_name": table_name, "action": "skipped_empty"}

        incoming_schema = self.schema_manager.infer_schema_from_dataframe(table_name, df)
        existing_tables = self.schema_manager.list_tables()
        action = "created"

        if table_name in existing_tables:
            existing_schema = self.schema_manager.get_schema(table_name)
            if self.schema_manager.schemas_match(incoming_schema, existing_schema):
                action = "appended"
            else:
                action = self._handle_conflict(table_name, incoming_schema, on_conflict)
                if action == "skipped":
                    return {"rows_inserted": 0, "table_name": table_name, "action": "skipped"}
                if action.startswith("renamed:"):
                    table_name = action.split(":", 1)[1]
                    incoming_schema.table_name = table_name
                    action = "created"

        if action == "created":
            self.schema_manager.create_table(incoming_schema)

        rows_inserted = self._insert_rows(df, table_name)
        return {"rows_inserted": rows_inserted, "table_name": table_name, "action": action}

    def _read_csv(self, path: Path) -> pd.DataFrame:
        try:
            df = pd.read_csv(path)
        except Exception as exc:
            raise ValueError(f"Failed to read CSV '{path}': {exc}") from exc
        df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
        return df

    def _handle_conflict(self, table_name: str, incoming_schema: TableSchema, on_conflict: str) -> str:
        if on_conflict == "replace":
            self.schema_manager.drop_table(table_name)
            return "created"
        if on_conflict == "rename":
            new_name = self._find_available_name(table_name)
            return f"renamed:{new_name}"
        if on_conflict == "skip":
            return "skipped"
        raise ConflictError(f"Table '{table_name}' exists with a different schema.")

    def _find_available_name(self, base: str) -> str:
        existing = self.schema_manager.list_tables()
        i = 1
        while f"{base}_{i}" in existing:
            i += 1
        return f"{base}_{i}"

    def _insert_rows(self, df: pd.DataFrame, table_name: str) -> int:
        cols = list(df.columns)
        placeholders = ", ".join("?" for _ in cols)
        col_names = ", ".join(cols)
        sql = f"INSERT INTO {table_name} ({col_names}) VALUES ({placeholders});"
        rows = [tuple(row) for row in df.itertuples(index=False, name=None)]
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.executemany(sql, rows)
                conn.commit()
        except sqlite3.Error as exc:
            logging.error("_insert_rows('%s') failed: %s", table_name, exc)
            raise
        return len(rows)


class ConflictError(Exception):
    """Raised when a CSV schema conflicts with an existing table."""