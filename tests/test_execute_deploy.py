"""ترتيب تنفيذ جمل النشر: كل DDL/DML في استدعاء منفصل، وكلهم على نفس الاتصال."""
import pytest

from etl import build_deploy_sql, execute_deploy

TABLE = "TBL_DATA"
COLS = "[A], [SYS_HASH]"
STAGING = "TBL_STAGING_X"


class FakeResult:
    def __init__(self, rowcount):
        self.rowcount = rowcount


class FakeConn:
    """بيحاكي قاعدة SQL Server: أي استدعاء فيه ALTER + UPDATE مع بعض بيفشل."""

    def __init__(self, added=7):
        self.added = added
        self.statements = []

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.statements.append(sql)
        upper = sql.upper()
        if "ALTER TABLE" in upper and "UPDATE " in upper:
            raise AssertionError(
                "SQL Server هيرمي Invalid column name: ALTER و UPDATE في نفس الاستدعاء")
        if sql.lstrip().upper().startswith("INSERT INTO " + TABLE.upper()):
            return FakeResult(self.added)
        return FakeResult(-1)


def run(added=7):
    conn = FakeConn(added)
    returned = execute_deploy(conn, build_deploy_sql(TABLE, COLS, STAGING))
    return conn, returned


def test_statements_run_in_order_on_one_connection():
    conn, added = run()
    heads = [s.strip().split()[0].upper() for s in conn.statements]
    assert heads == ["IF", "SELECT", "ALTER", "UPDATE", "UPDATE", "INSERT", "INSERT", "DROP"]
    assert added == 7


def test_alter_runs_before_the_updates_that_use_the_new_columns():
    conn, _ = run()
    alter = next(i for i, s in enumerate(conn.statements) if s.strip().upper().startswith("ALTER"))
    updates = [i for i, s in enumerate(conn.statements) if s.strip().upper().startswith("UPDATE")]
    assert updates and all(i > alter for i in updates)


def test_temp_table_scan_precedes_everything_that_uses_it():
    conn, _ = run()
    scan = next(i for i, s in enumerate(conn.statements) if "INTO #NEW_BATCH" in s)
    users = [i for i, s in enumerate(conn.statements)
             if "#NEW_BATCH" in s and i != scan and not s.strip().upper().startswith("IF")]
    assert all(i > scan for i in users)


def test_cleanup_drops_the_temp_table_last():
    conn, _ = run()
    assert conn.statements[-1].strip() == "DROP TABLE #NEW_BATCH;"


def test_rowcount_is_returned_and_negatives_become_zero():
    assert run(added=12)[1] == 12
    assert run(added=-1)[1] == 0
