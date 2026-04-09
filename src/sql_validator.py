"""
sql_validator.py
----------------
Validates SQL queries BEFORE they are executed.
Only SELECT queries against known tables and columns are allowed.
"""

import re
from dataclasses import dataclass

from schema_manager import SchemaManager


@dataclass
class ValidationResult:
    is_valid: bool
    error: str = ""
    sanitized_sql: str = ""


_SELECT_PATTERN = re.compile(r"^\s*SELECT\b", re.IGNORECASE)

_DANGEROUS_PATTERNS = [
    re.compile(r"--"),
    re.compile(r"/\*"),
    re.compile(r"\*/"),
    re.compile(r";.+", re.DOTALL),
    re.compile(r"\bDROP\b", re.IGNORECASE),
    re.compile(r"\bDELETE\b", re.IGNORECASE),
    re.compile(r"\bINSERT\b", re.IGNORECASE),
    re.compile(r"\bUPDATE\b", re.IGNORECASE),
    re.compile(r"\bCREATE\b", re.IGNORECASE),
    re.compile(r"\bALTER\b", re.IGNORECASE),
    re.compile(r"\bATTACH\b", re.IGNORECASE),
    re.compile(r"\bDETACH\b", re.IGNORECASE),
    re.compile(r"\bPRAGMA\b", re.IGNORECASE),
]


class SQLValidator:
    def __init__(self, schema_manager: SchemaManager) -> None:
        self.schema_manager = schema_manager

    def validate(self, sql: str) -> ValidationResult:
        # 1. Non-empty string
        if not isinstance(sql, str) or not sql.strip():
            return ValidationResult(is_valid=False, error="SQL query must be a non-empty string.")

        sql_clean = sql.strip()

        # 2. Dangerous patterns
        for pattern in _DANGEROUS_PATTERNS:
            if pattern.search(sql_clean):
                return ValidationResult(
                    is_valid=False,
                    error=f"Query contains disallowed pattern: '{pattern.pattern}'.",
                )

        # 3. Must start with SELECT
        if not _SELECT_PATTERN.match(sql_clean):
            return ValidationResult(is_valid=False, error="Only SELECT queries are allowed.")

        # 4. Table existence
        known_tables = self.schema_manager.list_tables()
        referenced_tables = self._extract_table_names(sql_clean)
        unknown_tables = [t for t in referenced_tables if t not in known_tables]
        if unknown_tables:
            return ValidationResult(
                is_valid=False,
                error=f"Unknown table(s): {unknown_tables}. Known tables: {known_tables}.",
            )

        # 5. Column existence (qualified columns only)
        for table in referenced_tables:
            schema = self.schema_manager.get_schema(table)
            if schema is None:
                continue
            known_cols = {c.name.lower() for c in schema.columns} | {"id"}
            referenced_cols = self._extract_column_names(sql_clean, table)
            unknown_cols = [c for c in referenced_cols if c not in known_cols]
            if unknown_cols:
                return ValidationResult(
                    is_valid=False,
                    error=f"Unknown column(s) in '{table}': {unknown_cols}.",
                )

        return ValidationResult(is_valid=True, sanitized_sql=sql_clean)

    def _extract_table_names(self, sql: str) -> list[str]:
        pattern = re.compile(
            r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)",
            re.IGNORECASE,
        )
        return [m.group(1).lower() for m in pattern.finditer(sql)]

    def _extract_column_names(self, sql: str, table: str) -> list[str]:
        pattern = re.compile(
            rf"\b{re.escape(table)}\.([a-zA-Z_][a-zA-Z0-9_]*)\b",
            re.IGNORECASE,
        )
        return [m.group(1).lower() for m in pattern.finditer(sql)]