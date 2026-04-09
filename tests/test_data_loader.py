"""tests/test_data_loader.py"""

import os
import sys
import sqlite3
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from data_loader import DataLoader, ConflictError
from schema_manager import SchemaManager


@pytest.fixture
def tmp_db(tmp_path):
    return str(tmp_path / "test.db")


@pytest.fixture
def sample_csv(tmp_path):
    path = tmp_path / "students.csv"
    path.write_text("name,age,gpa\nAlice,20,3.8\nBob,22,3.5\n")
    return str(path)


@pytest.fixture
def loader(tmp_db):
    return DataLoader(tmp_db)


# --------------------------------------------------------------------------- #

class TestLoadCsv:
    def test_creates_table_and_inserts_rows(self, loader, sample_csv, tmp_db):
        result = loader.load_csv(sample_csv, "students")
        assert result["rows_inserted"] == 2
        assert result["action"] == "created"

        with sqlite3.connect(tmp_db) as conn:
            rows = conn.execute("SELECT * FROM students;").fetchall()
        assert len(rows) == 2

    def test_appends_when_schema_matches(self, loader, sample_csv, tmp_db):
        loader.load_csv(sample_csv, "students")
        result = loader.load_csv(sample_csv, "students")
        assert result["action"] == "appended"
        assert result["rows_inserted"] == 2

        with sqlite3.connect(tmp_db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM students;").fetchone()[0]
        assert count == 4

    def test_conflict_raises_by_default(self, loader, sample_csv, tmp_path, tmp_db):
        loader.load_csv(sample_csv, "students")
        conflict_csv = tmp_path / "conflict.csv"
        conflict_csv.write_text("username,score\nAlice,100\n")
        with pytest.raises(ConflictError):
            loader.load_csv(str(conflict_csv), "students", on_conflict="ask")

    def test_conflict_replace(self, loader, sample_csv, tmp_path, tmp_db):
        loader.load_csv(sample_csv, "students")
        conflict_csv = tmp_path / "conflict.csv"
        conflict_csv.write_text("username,score\nAlice,100\n")
        result = loader.load_csv(str(conflict_csv), "students", on_conflict="replace")
        assert result["action"] == "created"
        assert result["rows_inserted"] == 1

    def test_conflict_rename(self, loader, sample_csv, tmp_path, tmp_db):
        loader.load_csv(sample_csv, "students")
        conflict_csv = tmp_path / "conflict.csv"
        conflict_csv.write_text("username,score\nAlice,100\n")
        result = loader.load_csv(str(conflict_csv), "students", on_conflict="rename")
        assert result["table_name"] == "students_1"
        assert result["rows_inserted"] == 1

    def test_conflict_skip(self, loader, sample_csv, tmp_path, tmp_db):
        loader.load_csv(sample_csv, "students")
        conflict_csv = tmp_path / "conflict.csv"
        conflict_csv.write_text("username,score\nAlice,100\n")
        result = loader.load_csv(str(conflict_csv), "students", on_conflict="skip")
        assert result["action"] == "skipped"
        assert result["rows_inserted"] == 0

    def test_file_not_found(self, loader):
        with pytest.raises(FileNotFoundError):
            loader.load_csv("/nonexistent/path.csv", "t")

    def test_empty_csv(self, loader, tmp_path):
        empty = tmp_path / "empty.csv"
        empty.write_text("name,age\n")
        result = loader.load_csv(str(empty), "empty_table")
        assert result["action"] == "skipped_empty"
        assert result["rows_inserted"] == 0

    def test_id_pk_is_autoincrement(self, loader, sample_csv, tmp_db):
        loader.load_csv(sample_csv, "students")
        with sqlite3.connect(tmp_db) as conn:
            rows = conn.execute("SELECT id FROM students ORDER BY id;").fetchall()
        ids = [r[0] for r in rows]
        assert ids == [1, 2]
