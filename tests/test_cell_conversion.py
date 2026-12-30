"""القارئ الجديد لازم يطابق pd.read_excel(dtype=str) خلية بخلية."""
import datetime

import openpyxl
import pandas as pd
import pytest

from etl import rows_to_frame

try:
    import python_calamine as pc
    HAS_CALAMINE = True
except ImportError:  # pragma: no cover
    HAS_CALAMINE = False

pytestmark = pytest.mark.skipif(not HAS_CALAMINE, reason="python-calamine مش متثبت")


def build(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Main"
    ws.append(["CBR", "CNO", "CNAME", "CDAT1", "CAMT", "N1", "N2", "N3", "N4"])
    ws.append([1e20, 1e16, 4123456789012345, datetime.date(2024, 1, 5), "NULL", "N/A", "None", "nan", "NA"])
    ws.append(["n/a", "null", "#N/A", "<NA>", 0, 1.0, -0.0, 1.5, "x" * 450])
    ws.append([True, False, "", None, "  x  ", 1234567890123456, 0.1, 7, "n/a"])
    wb.save(path)
    return str(path)


def read_ours(path):
    wb = pc.CalamineWorkbook.from_path(path)
    return rows_to_frame(list(wb.get_sheet_by_name(wb.sheet_names[0]).iter_rows()))


def normalise(df):
    return df.fillna("<<NA>>").astype(str).values.tolist()


def test_cells_match_pandas_cell_by_cell(tmp_path):
    path = build(tmp_path / "cells.xlsx")
    ours = normalise(read_ours(path))
    theirs = normalise(pd.read_excel(path, header=None, dtype=str, engine="calamine"))
    assert ours == theirs


def test_big_numbers_are_not_scientific(tmp_path):
    path = build(tmp_path / "cells.xlsx")
    ours = normalise(read_ours(path))
    assert ours[1][0] == "100000000000000000000"
    assert ours[1][1] == "10000000000000000"
    assert ours[1][2] == "4123456789012345"
    assert ours[3][5] == "1234567890123456"


def test_na_strings_become_null(tmp_path):
    path = build(tmp_path / "cells.xlsx")
    ours = normalise(read_ours(path))
    assert ours[1][4] == "<<NA>>"   # NULL
    assert ours[1][5] == "<<NA>>"   # N/A
    assert ours[1][6] == "<<NA>>"   # None
    assert ours[1][7] == "<<NA>>"   # nan
    assert ours[2][0] == "<<NA>>"   # n/a
    assert ours[2][1] == "<<NA>>"   # null
    assert ours[3][8] == "<<NA>>"   # n/a


def test_text_that_only_looks_like_na_is_kept(tmp_path):
    """نص مش في قايمة pandas (مثلاً 'nUlL') بيفضل نص."""
    path = tmp_path / "case.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["CBR"])
    ws.append(["nUlL"])
    wb.save(path)
    ours = normalise(read_ours(str(path)))
    theirs = normalise(pd.read_excel(str(path), header=None, dtype=str, engine="calamine"))
    assert ours == theirs
