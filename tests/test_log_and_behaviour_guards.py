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


def test_failed_file_is_counted_and_logged():
    from etl import ETLOrchestrator

    orch = object.__new__(ETLOrchestrator)
    orch.failed_files = 0
    orch.messages = []
    orch._log = lambda msg, level="INFO": orch.messages.append((level, msg))
    orch._mark_file_failed("a.xlsx", "boom")
    orch._mark_file_failed("b.xlsx", "boom")
    assert orch.failed_files == 2
    assert all(level == "ERROR" for level, _ in orch.messages)


def test_run_returns_a_summary_and_gui_does_not_claim_success_on_failures():
    src = source()
    assert '"files_failed": self.failed_files' in src
    gui = os.path.join(os.path.dirname(SRC), "gui.py")
    with open(gui, encoding="utf-8") as f:
        gui_src = f.read()
    assert 'result.get("files_failed")' in gui_src
    assert 'if result.get("aborted")' in gui_src
