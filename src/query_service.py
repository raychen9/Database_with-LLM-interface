"""
query_service.py
----------------
Orchestrates the query flow:
  User NL question → LLM Adapter → SQL Validator → SQLite execution → results

The CLI must NOT touch the database directly; all DB access goes through here.
"""

import sqlite3
import logging

from schema_manager import SchemaManager
from sql_validator import SQLValidator, ValidationResult

logger = logging.getLogger(__name__)


class QueryService:
    """
    Orchestrates query processing.

    Parameters
    ----------
    db_path        : str            – path to SQLite database
    schema_manager : SchemaManager  – shared schema manager
    llm_adapter    : optional LLMAdapter – if None, only raw-SQL mode works
    """

    def __init__(
        self,
        db_path: str,
        schema_manager: SchemaManager,
        llm_adapter=None,
    ) -> None:
        self.db_path = db_path
        self.schema_manager = schema_manager
        self.validator = SQLValidator(schema_manager)
        self.llm_adapter = llm_adapter

    # ---------------------------------------------------------------------- #
    #  Public API                                                              #
    # ---------------------------------------------------------------------- #

    def query_natural_language(self, user_question: str) -> dict:
        """
        Translate *user_question* to SQL via the LLM, validate, and execute.

        Returns
        -------
        dict with keys:
            success      : bool
            rows         : list[dict]  (empty on failure)
            columns      : list[str]
            sql          : str         (the generated SQL)
            explanation  : str
            error        : str         (empty on success)
        """
        if self.llm_adapter is None:
            return _error_result("LLM adapter is not configured.")

        translation = self.llm_adapter.translate(user_question)
        sql = translation["sql"]
        explanation = translation["explanation"]

        if not sql:
            return _error_result("LLM did not produce a SQL query.", sql=sql)

        validation = self.validator.validate(sql)
        if not validation.is_valid:
            return _error_result(
                f"LLM produced invalid SQL: {validation.error}",
                sql=sql,
                explanation=explanation,
            )

        return self._execute(validation.sanitized_sql, explanation=explanation)

    def query_raw_sql(self, sql: str) -> dict:
        """
        Validate *sql* and execute it.  Used for direct-SQL mode (Step 1).

        Returns the same dict shape as query_natural_language.
        """
        validation = self.validator.validate(sql)
        if not validation.is_valid:
            return _error_result(f"Invalid SQL: {validation.error}", sql=sql)
        return self._execute(validation.sanitized_sql)

    def list_tables(self) -> list[str]:
        """Delegate to SchemaManager — no direct DB access needed."""
        return self.schema_manager.list_tables()

    def describe_table(self, table_name: str):
        """Return TableSchema or None."""
        return self.schema_manager.get_schema(table_name)

    # ---------------------------------------------------------------------- #
    #  Internal helpers                                                        #
    # ---------------------------------------------------------------------- #

    def _execute(self, sql: str, explanation: str = "") -> dict:
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.execute(sql)
                rows_raw = cursor.fetchall()
                if rows_raw:
                    columns = list(rows_raw[0].keys())
                    rows = [dict(r) for r in rows_raw]
                else:
                    columns = [d[0] for d in cursor.description] if cursor.description else []
                    rows = []
            return {
                "success": True,
                "rows": rows,
                "columns": columns,
                "sql": sql,
                "explanation": explanation,
                "error": "",
            }
        except sqlite3.Error as exc:
            logger.error("Query execution failed: %s | SQL: %s", exc, sql)
            return _error_result(f"Database error: {exc}", sql=sql)


# --------------------------------------------------------------------------- #
#  Helpers                                                                     #
# --------------------------------------------------------------------------- #

def _error_result(error: str, sql: str = "", explanation: str = "") -> dict:
    return {
        "success": False,
        "rows": [],
        "columns": [],
        "sql": sql,
        "explanation": explanation,
        "error": error,
    }
