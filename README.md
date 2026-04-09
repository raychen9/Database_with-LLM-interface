# Database with LLM Interface

> EC530 Assignment — Building Data Systems with LLM Interfaces  
> Boston University, Spring 2026

## System Overview

This project implements a modular data system that lets users query a SQLite database using natural language. An LLM translates the question into SQL, which is then validated and executed safely.

### Architecture

```
User
 │
 ▼
CLI Interface  (entry point only — no direct DB access)
 │                     │
 ▼ (query flow)        ▼ (ingestion flow)
Query Service         Data Loader
 │                     │
 ▼                     ▼
LLM Adapter ──────► Schema Manager
 │
 ▼
SQL Validator
 │
 ▼
SQLite Database
```

### Components

| Module | Responsibility |
|---|---|
| `schema_manager.py` | Discover tables, infer/compare schemas, CRUD table definitions |
| `data_loader.py` | Read CSV → validate → insert rows (no `df.to_sql()`) |
| `sql_validator.py` | Validate SQL at structural level before execution |
| `llm_adapter.py` | Translate NL → SQL via Claude API (never executes SQL) |
| `query_service.py` | Orchestrate query flow; only layer that touches the DB for reads |
| `cli.py` | User-facing interface; delegates everything to services |

### Key Design Decisions

- **CLI has no DB access** — enforced by architecture, not convention. All reads go through `QueryService`.
- **LLM output is untrusted** — every SQL string from the LLM passes through `SQLValidator` before execution.
- **No `df.to_sql()`** — `DataLoader` manually builds `CREATE TABLE` DDL and uses `executemany` with parameterised queries.
- **Auto PK** — every created table gets `id INTEGER PRIMARY KEY AUTOINCREMENT` automatically.
- **Schema conflict resolution** — supports replace / rename / skip strategies, surfaced to the user via CLI.

---

## Setup

### 1. Clone and create virtual environment

```bash
git clone https://github.com/raychen9/Database_with-LLM-interface.git
cd Database_with-LLM-interface

python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows
.venv\Scripts\activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Set API key (optional — only needed for `ask` command)

```bash
# macOS/Linux
export ANTHROPIC_API_KEY="sk-ant-..."

# Windows PowerShell
$env:ANTHROPIC_API_KEY="sk-ant-..."
```

> ⚠️ Never commit your API key. Add `.env` to `.gitignore`.

---

## Running the App

```bash
cd src
python cli.py          # uses database.db by default
python cli.py my.db    # use a custom database file
```

### Available Commands

```
load <csv_path> [table_name]  – Load a CSV into the database
tables                        – List all tables
describe <table>              – Show table schema
sql <query>                   – Execute a raw SELECT query
ask <question>                – Natural language query (needs API key)
help                          – Show help
exit                          – Quit
```

### Example Session

```
>> load data/students.csv students
Loaded 6 row(s) into 'students' (created).

>> tables
Tables: students

>> describe students
Table: students
  Column               Type
  -------------------- ----------
  id                   INTEGER (PK)
  name                 TEXT
  age                  INTEGER
  major                TEXT
  gpa                  REAL

>> sql SELECT * FROM students WHERE gpa > 3.5;
name   | age | major            | gpa
-------+-----+------------------+----
Alice  | 20  | Computer Science | 3.8
Diana  | 23  | Computer Science | 3.9
Frank  | 24  | Physics          | 3.6

>> ask show me the top student by GPA
Thinking…
Generated SQL: SELECT * FROM students ORDER BY gpa DESC LIMIT 1;
Explanation  : Returns the student with the highest GPA.

name  | age | major            | gpa
------+-----+------------------+----
Diana | 23  | Computer Science | 3.9
```

---

## Running Tests

```bash
pytest tests/ -v
```

With coverage:

```bash
pytest tests/ -v --cov=src --cov-report=term-missing
```

---

## LLM Integration Notes

- The `LLMAdapter` sends schema context + user question to Claude.
- The response is parsed to extract SQL and explanation.
- SQL is immediately handed to `SQLValidator` — if invalid, it is **never executed**.
- The LLM does NOT define validator behavior. Tests define behavior; the LLM helped implement.

### Demonstrated LLM Bug (caught by tests)

See `tests/test_sql_validator.py` → `TestLLMGeneratedCodeRegression`.  
The initial LLM-suggested regex for `_extract_table_names` consumed trailing parentheses (e.g., `ghost)`) as part of the table name, causing subquery injection to slip through validation. The test caught this; the fix was tightening the regex to `[a-zA-Z_][a-zA-Z0-9_]*`.

---

## CI/CD

GitHub Actions runs `pytest` on every push. See `.github/workflows/ci.yml`.

---

## References

- *Designing Data-Intensive Applications*, Martin Kleppmann
- *Test Driven Development by Example*, Kent Beck  
- [Pytest Documentation](https://docs.pytest.org)
- [Building LLM applications for production](https://huyenchip.com/2023/04/11/llm-engineering.html), Chip Huyen
