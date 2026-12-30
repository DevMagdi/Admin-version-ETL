"""حراسة السلوك: رسالة اللوج والكود اللي مش المفروض يتغير."""
import os

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "etl.py")


def source():
    with open(SRC, encoding="utf-8") as f:
        return f.read()


def test_batch_log_message_is_unchanged():
    assert 'f"    ➕ Batch processed. New unique records: {batch_added}"' in source()


def test_archive_and_rejects_logic_still_present():
    src = source()
    assert "def archive_file" in src
    assert "SYS_FILES_LOG" in src


def test_to_sql_no_longer_replaces_the_staging_table():
    src = source()
    assert "if_exists='replace'" not in src
    assert "if_exists='append'" in src


def test_no_ltrim_in_executable_code():
    src = source()
    code_lines = [ln for ln in src.splitlines() if "LTRIM" in ln.upper()]
    # مسموح بس في تعليق/توثيق الدالة، مش في SQL
    assert all(ln.strip().startswith("#") or "المقارنة" in ln for ln in code_lines)
