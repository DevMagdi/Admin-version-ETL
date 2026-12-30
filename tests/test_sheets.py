"""قراءة الإكسل: شيت ورا شيت، دفعات، وقاعدة تخطي الشيتات المجهولة."""
import openpyxl
import pandas as pd
import pytest

from etl import ETLOrchestrator, find_header_row, rows_to_frame, sheet_has_known_header

KNOWN = {"CBR", "CNO", "CNAME", "CAMT"}


def make_book(path, sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets:
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    wb.save(path)
    return str(path)


def make_orch(known=KNOWN, read_extra_sheets=False):
    orch = object.__new__(ETLOrchestrator)
    orch.global_schema_map = {c: c for c in known}
    orch._warned_unknown_cols = set()
    orch.read_extra_sheets = read_extra_sheets
    orch.rows_dropped = 0
    orch.messages = []
    orch._log = lambda msg, level="INFO": orch.messages.append((level, msg))
    return orch


def read_all(orch, path, chunk_size=100000):
    return list(orch.read_file_chunks(path, chunk_size=chunk_size))


def test_sheet_has_known_header():
    assert sheet_has_known_header([["CBR", "CNAME"], ["1", "x"]], KNOWN)
    assert not sheet_has_known_header([["FOO", "BAR"], ["1", "2"]], KNOWN)
    assert not sheet_has_known_header([], KNOWN)


def test_first_sheet_only_by_default(tmp_path):
    """شيت Summary بنفس أسماء الأعمدة ميتستوردش افتراضيًا."""
    path = make_book(tmp_path / "book.xlsx", [
        ("Main", [["CBR", "CNAME"], ["1", "محمد"], ["2", "علي"]]),
        ("Summary", [["CBR", "CNAME"], ["3", "سارة"]]),
    ])
    orch = make_orch()
    values = pd.concat(read_all(orch, path), ignore_index=True)
    assert "سارة" not in values.to_string()
    assert any("Skipping extra sheet 'Summary'" in m for _, m in orch.messages)


def test_extra_sheets_read_when_enabled_and_header_matches(tmp_path):
    path = make_book(tmp_path / "book.xlsx", [
        ("Main", [["CBR", "CNAME"], ["1", "محمد"]]),
        ("Second", [["CBR", "CNAME"], ["2", "علي"]]),
    ])
    orch = make_orch(read_extra_sheets=True)
    values = pd.concat(read_all(orch, path), ignore_index=True)
    assert len(values) == 4
    assert "علي" in values.to_string()


def test_unknown_sheet_is_skipped_with_warning(tmp_path):
    path = make_book(tmp_path / "book.xlsx", [
        ("Main", [["CBR", "CNAME"], ["1", "محمد"]]),
        ("Junk", [["FOO", "BAR"], ["zzz", "yyy"]]),
    ])
    orch = make_orch(read_extra_sheets=True)
    values = pd.concat(read_all(orch, path), ignore_index=True)
    assert "zzz" not in values.to_string()
    warnings = [m for level, m in orch.messages if level == "WARNING"]
    assert any("Skipping sheet 'Junk'" in m for m in warnings)


def test_first_sheet_is_always_read_even_without_known_header(tmp_path):
    """سلوك قديم: الشيت الأول بيتقرا بالـfallback حتى لو ترويسته مش معروفة."""
    path = make_book(tmp_path / "book.xlsx", [
        ("First", [["FOO", "BAR"], ["a", "b"]]),
        ("Second", [["CBR", "CNAME"], ["1", "محمد"]]),
    ])
    orch = make_orch(read_extra_sheets=True)
    values = pd.concat(read_all(orch, path), ignore_index=True)
    assert "a" in values.to_string()
    assert "محمد" in values.to_string()


def test_chunks_are_batched(tmp_path):
    rows = [["CBR", "CNAME"]] + [[str(i), f"name{i}"] for i in range(25)]
    path = make_book(tmp_path / "book.xlsx", [("Main", rows)])
    orch = make_orch()
    chunks = read_all(orch, path, chunk_size=10)
    assert len(chunks) >= 2
    assert sum(len(c) for c in chunks) == 26
    assert max(len(c) for c in chunks) <= 20 + 10


def test_chunk_values_match_pandas_dtype_str(tmp_path):
    """القيم اللي بنقراها لازم تطابق pd.read_excel(dtype=str) عشان الهاش ميتغيرش."""
    path = make_book(tmp_path / "book.xlsx", [("Main", [
        ["CBR", "CNAME", "CAMT"],
        [1, "محمد علي", 100.0],
        [2, None, 0.5],
        ["", "x", 0],
    ])])
    orch = make_orch()
    ours = pd.concat(read_all(orch, path), ignore_index=True)
    theirs = pd.read_excel(path, header=None, dtype=str, engine="calamine")

    def norm(df):
        return df.fillna("<<NA>>").astype(str).values.tolist()

    assert norm(ours) == norm(theirs)


def test_empty_sheet_is_ignored(tmp_path):
    path = make_book(tmp_path / "book.xlsx", [
        ("Empty", []),
        ("Main", [["CBR"], ["1"]]),
    ])
    orch = make_orch(read_extra_sheets=True)
    values = pd.concat(read_all(orch, path), ignore_index=True)
    assert "1" in values.to_string()


def test_rows_to_frame_keeps_empty_cells_as_nan():
    df = rows_to_frame([["a", None, ""], [1, 2.5, True]])
    assert pd.isna(df.iloc[0, 1]) and pd.isna(df.iloc[0, 2])
    assert df.iloc[1, 0] == "1"
    assert df.iloc[1, 1] == "2.5"
    assert df.iloc[1, 2] == "True"


def test_find_header_row_locates_header_and_returns_clean_names():
    rows = [["", "", ""], ["CBR", "CNAME", "CAMT"], ["1", "x", "2"]]
    index, cols = find_header_row(rows, KNOWN)
    assert index == 1
    assert cols == ["CBR", "CNAME", "CAMT"]
    assert find_header_row([["FOO", "BAR"]], KNOWN) == (-1, None)


def test_each_sheet_gets_its_own_header_detection(tmp_path):
    """ترويسة الشيت التاني متتستوردش كصف بيانات: مفتاح الشيت بيتغير."""
    path = make_book(tmp_path / "book.xlsx", [
        ("Main", [["CBR", "CNAME"], ["1", "محمد"]]),
        ("Second", [["CBR", "CNAME"], ["2", "علي"]]),
    ])
    orch = make_orch(read_extra_sheets=True)
    seen = []
    for chunk in orch.read_file_chunks(path):
        seen.append(orch._current_sheet_key[1])
    assert seen == ["Main", "Second"]
    assert orch._current_sheet_key[0] == str(path)


def test_sheet_row_count_is_logged(tmp_path):
    path = make_book(tmp_path / "book.xlsx", [("Main", [["CBR", "CNAME"], ["1", "x"], ["2", "y"]])])
    orch = make_orch()
    read_all(orch, path)
    assert any("Sheet 'Main': 3 rows" in m for _, m in orch.messages)
