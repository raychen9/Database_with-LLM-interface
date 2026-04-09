"""
cli.py
------
Command-line interface.
IMPORTANT: The CLI never accesses the database directly.
All operations go through DataLoader or QueryService.
"""

import os
import sys
from pathlib import Path

# Make src importable when running directly
sys.path.insert(0, str(Path(__file__).parent))

from schema_manager import SchemaManager
from data_loader import DataLoader, ConflictError
from query_service import QueryService


# --------------------------------------------------------------------------- #
#  Display helpers                                                             #
# --------------------------------------------------------------------------- #

def _print_table(columns: list[str], rows: list[dict]) -> None:
    if not rows:
        print("(no rows returned)")
        return
    widths = {col: len(col) for col in columns}
    for row in rows:
        for col in columns:
            widths[col] = max(widths[col], len(str(row.get(col, ""))))
    header = " | ".join(col.ljust(widths[col]) for col in columns)
    separator = "-+-".join("-" * widths[col] for col in columns)
    print(header)
    print(separator)
    for row in rows:
        print(" | ".join(str(row.get(col, "")).ljust(widths[col]) for col in columns))


def _build_services(db_path: str):
    """Create shared SchemaManager, DataLoader, and QueryService."""
    schema_manager = SchemaManager(db_path)
    data_loader = DataLoader(db_path)

    llm_adapter = None
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            from llm_adapter import LLMAdapter
            llm_adapter = LLMAdapter(schema_manager)
        except Exception as exc:
            print(f"[warning] LLM adapter unavailable: {exc}")

    query_service = QueryService(db_path, schema_manager, llm_adapter)
    return data_loader, query_service


# --------------------------------------------------------------------------- #
#  Main CLI loop                                                               #
# --------------------------------------------------------------------------- #

HELP_TEXT = """
Commands:
  load <csv_path> [table_name]  – Load a CSV file into the database
  tables                        – List all tables
  describe <table>              – Show table schema
  sql <query>                   – Execute a raw SELECT query
  ask <question>                – Ask a natural language question (requires API key)
  help                          – Show this help
  exit / quit                   – Exit
"""


def run_cli(db_path: str = "database.db") -> None:
    print("=== LLM-Powered SQL Assistant ===")
    print(f"Database: {db_path}")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("[info] ANTHROPIC_API_KEY not set — 'ask' command disabled.")
    print("Type 'help' for commands.\n")

    data_loader, query_service = _build_services(db_path)

    while True:
        try:
            line = input(">> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye!")
            break

        if not line:
            continue

        parts = line.split(maxsplit=1)
        command = parts[0].lower()
        args = parts[1] if len(parts) > 1 else ""

        # ------------------------------------------------------------------ #
        if command in ("exit", "quit"):
            print("Bye!")
            break

        elif command == "help":
            print(HELP_TEXT)

        # ------------------------------------------------------------------ #
        elif command == "tables":
            tables = query_service.list_tables()
            if tables:
                print("Tables:", ", ".join(tables))
            else:
                print("No tables found.")

        # ------------------------------------------------------------------ #
        elif command == "describe":
            if not args:
                print("Usage: describe <table_name>")
                continue
            schema = query_service.describe_table(args.strip())
            if schema is None:
                print(f"Table '{args}' not found.")
            else:
                print(f"\nTable: {schema.table_name}")
                print(f"  {'Column':<20} {'Type'}")
                print(f"  {'-'*20} {'-'*10}")
                print(f"  {'id':<20} INTEGER (PK)")
                for col in schema.columns:
                    print(f"  {col.name:<20} {col.dtype}")

        # ------------------------------------------------------------------ #
        elif command == "load":
            load_parts = args.split()
            if not load_parts:
                print("Usage: load <csv_path> [table_name]")
                continue
            csv_path = load_parts[0]
            table_name = load_parts[1] if len(load_parts) > 1 else Path(csv_path).stem

            try:
                result = data_loader.load_csv(csv_path, table_name, on_conflict="ask")
                print(
                    f"Loaded {result['rows_inserted']} row(s) into "
                    f"'{result['table_name']}' ({result['action']})."
                )
            except ConflictError as exc:
                print(f"Schema conflict: {exc}")
                choice = input("  Action — [r]eplace / [n]ew name / [s]kip: ").strip().lower()
                mapping = {"r": "replace", "n": "rename", "s": "skip"}
                on_conflict = mapping.get(choice, "skip")
                result = data_loader.load_csv(csv_path, table_name, on_conflict=on_conflict)
                print(
                    f"Loaded {result['rows_inserted']} row(s) into "
                    f"'{result['table_name']}' ({result['action']})."
                )
            except (FileNotFoundError, ValueError) as exc:
                print(f"Error: {exc}")

        # ------------------------------------------------------------------ #
        elif command == "sql":
            if not args:
                print("Usage: sql <SELECT query>")
                continue
            result = query_service.query_raw_sql(args)
            if result["success"]:
                _print_table(result["columns"], result["rows"])
            else:
                print(f"Error: {result['error']}")

        # ------------------------------------------------------------------ #
        elif command == "ask":
            if not args:
                print("Usage: ask <natural language question>")
                continue
            if not os.environ.get("ANTHROPIC_API_KEY"):
                print("Error: ANTHROPIC_API_KEY is not set.")
                continue
            print("Thinking…")
            result = query_service.query_natural_language(args)
            if result["success"]:
                print(f"\nGenerated SQL: {result['sql']}")
                print(f"Explanation  : {result['explanation']}\n")
                _print_table(result["columns"], result["rows"])
            else:
                print(f"Error: {result['error']}")
                if result["sql"]:
                    print(f"(Attempted SQL: {result['sql']})")

        # ------------------------------------------------------------------ #
        else:
            print(f"Unknown command '{command}'. Type 'help' for usage.")


if __name__ == "__main__":
    db = sys.argv[1] if len(sys.argv) > 1 else "database.db"
    run_cli(db)
