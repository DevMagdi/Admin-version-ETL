"""أنواع أعمدة الـstaging."""
import pytest
from sqlalchemy.types import CHAR, NVARCHAR

import pandas as pd

from etl import (
    STAGING_MAX_LEN,
    STAGING_MIN_LEN,
    STAGING_TABLE_PREFIX,
    _type_signature,
    build_staging_dtypes,
    build_staging_sql,
    new_staging_table_name,
    quote_ident,
)

STAGING = "TBL_STAGING_ABCD1234"


def test_sys_columns_have_fixed_types():
    df = pd.DataFrame({
        "SYS_HASH": ["a" * 32],
        "SYS_FOLDER": ["f"],
        "SYS_FILE": ["x.xlsx"],
        "CBR": ["1"],
    })
    dtypes = build_staging_dtypes(df)
    assert isinstance(dtypes["SYS_HASH"], CHAR) and dtypes["SYS_HASH"].length == 32
    assert isinstance(dtypes["SYS_FOLDER"], NVARCHAR) and dtypes["SYS_FOLDER"].length == 255
    assert isinstance(dtypes["SYS_FILE"], NVARCHAR) and dtypes["SYS_FILE"].length == 255


def test_plain_columns_use_actual_max_length_with_floor_and_ceiling():
    df = pd.DataFrame({
        "SHORT": ["ab", "abc"],                                # أطول قيمة 3 -> الحد الأدنى 400
        "MID": ["x" * 900, "y"],                               # أطول من الحد الأدنى
        "LONG": ["y" * (STAGING_MAX_LEN + 1), "z"],            # أطول من السقف -> MAX
    })
    dtypes = build_staging_dtypes(df)
    assert dtypes["SHORT"].length == STAGING_MIN_LEN
    assert dtypes["MID"].length == 900
    assert dtypes["LONG"].length is None  # NVARCHAR(MAX)


def test_no_nvarchar_max_for_normal_columns():
    df = pd.DataFrame({"CBR": ["1", "2"], "CNAME": ["محمد", "علي"]})
    sql = build_staging_sql(df, STAGING)
    assert "NVARCHAR(MAX)" not in sql
    assert "[CBR] NVARCHAR(400) NULL" in sql
    assert "[SYS_HASH] CHAR(32) NULL" not in sql  # العمود مش موجود في df ده


def test_staging_sql_has_char32_for_hash():
    df = pd.DataFrame({"CBR": ["1"], "SYS_HASH": ["a" * 32]})
    sql = build_staging_sql(df, STAGING)
    assert "[SYS_HASH] CHAR(32) NULL" in sql
    assert f"CREATE TABLE {STAGING}" in sql


def test_type_signature():
    assert _type_signature(CHAR(32)) == ("char", 32)
    assert _type_signature(NVARCHAR(400)) == ("nvarchar", 400)
    assert _type_signature(NVARCHAR(None)) == ("nvarchar", None)


def test_quote_ident_escapes_brackets():
    assert quote_ident("CBR") == "[CBR]"
    assert quote_ident("we]ird") == "[we]]ird]"


def test_staging_table_name_is_unique_per_run():
    names = {new_staging_table_name() for _ in range(50)}
    assert len(names) == 50
    assert all(n.startswith(STAGING_TABLE_PREFIX) for n in names)
    assert all(len(n) <= 128 for n in names)
