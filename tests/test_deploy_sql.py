"""SQL النشر: بدون LTRIM، ومسحة واحدة على الـstaging."""
import re

from etl import build_deploy_sql

TABLE = "TBL_DATA"
COLS = "[CBR], [CNAME], [SYS_HASH]"
STAGING = "TBL_STAGING_ABCD1234"


def sql():
    return build_deploy_sql(TABLE, COLS, STAGING)


def test_no_ltrim_rtrim_in_any_statement():
    for name, statement in sql().items():
        assert "LTRIM" not in statement.upper(), name
        assert "RTRIM" not in statement.upper(), name


def test_hash_compared_directly_against_index_and_target():
    statements = sql()
    assert "ON M.SYS_HASH = B.SYS_HASH" in statements["flag_index"]
    assert "ON T.SYS_HASH = B.SYS_HASH" in statements["flag_target"]


def test_only_one_scan_of_staging():
    statements = sql()
    staging_mentions = sum(s.count(STAGING) for s in statements.values())
    assert staging_mentions == 1, "لازم مسحة واحدة بس على جدول الـstaging"
    assert STAGING in statements["scan"]
    assert STAGING not in statements["insert_main"]
    assert STAGING not in statements["insert_index"]


def test_inserts_read_from_the_batch_temp_table():
    statements = sql()
    assert "INSERT INTO TBL_DATA ([CBR], [CNAME], [SYS_HASH])" in statements["insert_main"]
    assert "FROM #NEW_BATCH" in statements["insert_main"]
    assert "WHERE _SYS_IN_INDEX = 0 AND _SYS_IN_TARGET = 0" in statements["insert_main"]
    assert "INSERT INTO SYS_MASTER_INDEX (SYS_HASH)" in statements["insert_index"]
    assert "WHERE _SYS_IN_INDEX = 0" in statements["insert_index"]


def test_scan_is_distinct_into_temp():
    scan = sql()["scan"]
    assert scan.strip().startswith("SELECT DISTINCT")
    assert "INTO #NEW_BATCH" in scan


def test_temp_table_is_reset_before_use_and_dropped_after():
    statements = sql()
    assert "DROP TABLE #NEW_BATCH" in statements["reset"]
    assert statements["cleanup"].strip() == "DROP TABLE #NEW_BATCH;"


def test_flag_columns_are_added_with_default_zero():
    add = sql()["add_columns"]
    assert add.strip().startswith("ALTER TABLE #NEW_BATCH ADD")
    assert "_SYS_IN_INDEX BIT NOT NULL DEFAULT 0" in add
    assert "_SYS_IN_TARGET BIT NOT NULL DEFAULT 0" in add


def test_flags_do_not_leak_into_the_inserted_column_list():
    statements = sql()
    for name in ("scan", "insert_main"):
        assert "_SYS_IN_INDEX" not in statements[name].split("FROM")[0] or name == "insert_main"
    assert re.search(r"INSERT INTO TBL_DATA \(\[CBR\], \[CNAME\], \[SYS_HASH\]\)", statements["insert_main"])


def test_ddl_and_dml_are_never_in_the_same_statement():
    """SQL Server بيكومبايل الدفعة كلها: ALTER + UPDATE مع بعض = Invalid column name."""
    for name, statement in sql().items():
        upper = statement.upper()
        assert not ("ALTER TABLE" in upper and "UPDATE " in upper), name
        assert statement.count(";") <= 1, name


def test_no_statement_contains_two_statements():
    for name, statement in sql().items():
        assert len([p for p in statement.split(";") if p.strip()]) <= 1, name
