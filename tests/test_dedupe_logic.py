"""منطق منع التكرار: القديم والجديد لازم يدّوا نفس النتيجة بالحرف.

بنشغّل الجمل المولّدة من build_deploy_sql على SQLite بعد ترجمة مكافئة
(IN (SELECT ...) بدل JOIN في تحديث الأعلام — نفس المعنى بالظبط).
"""
import random
import re
import sqlite3

from etl import build_deploy_sql

TABLE = "TBL_DATA"
STAGING = "TBL_STAGING_TEST"
COLS = "[A], [SYS_HASH]"


def fresh_db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE SYS_MASTER_INDEX (SYS_HASH TEXT PRIMARY KEY)")
    conn.execute(f"CREATE TABLE {TABLE} (ID INTEGER PRIMARY KEY AUTOINCREMENT, A TEXT, SYS_HASH TEXT)")
    conn.execute(f"CREATE TABLE {STAGING} (A TEXT, SYS_HASH TEXT)")
    return conn


def seed(conn, index_hashes, target_rows, staging_rows):
    conn.executemany("INSERT INTO SYS_MASTER_INDEX (SYS_HASH) VALUES (?)", [(h,) for h in index_hashes])
    conn.executemany(f"INSERT INTO {TABLE} (A, SYS_HASH) VALUES (?, ?)", target_rows)
    conn.executemany(f"INSERT INTO {STAGING} (A, SYS_HASH) VALUES (?, ?)", staging_rows)
    conn.commit()


def run_old(conn):
    cur = conn.execute(f"""
        INSERT INTO {TABLE} ({COLS})
        SELECT DISTINCT {COLS} FROM {STAGING} AS S
        WHERE NOT EXISTS (SELECT 1 FROM SYS_MASTER_INDEX AS M WHERE M.SYS_HASH = S.SYS_HASH)
          AND NOT EXISTS (SELECT 1 FROM {TABLE} AS T WHERE T.SYS_HASH = S.SYS_HASH)
    """)
    added = cur.rowcount
    conn.execute(f"""
        INSERT INTO SYS_MASTER_INDEX (SYS_HASH)
        SELECT DISTINCT SYS_HASH FROM {STAGING} AS S
        WHERE NOT EXISTS (SELECT 1 FROM SYS_MASTER_INDEX AS M WHERE M.SYS_HASH = S.SYS_HASH)
    """)
    conn.commit()
    return added


def to_sqlite(statements):
    scan = statements["scan"]
    match = re.match(r"SELECT DISTINCT (.+?)\s+INTO #NEW_BATCH\s+FROM (\w+);", scan, re.S)
    assert match, scan
    sqls = [f"CREATE TEMP TABLE NEW_BATCH AS SELECT DISTINCT {match.group(1)} FROM {match.group(2)};"]
    assert statements["add_columns"].strip() == (
        "ALTER TABLE #NEW_BATCH ADD _SYS_IN_INDEX BIT NOT NULL DEFAULT 0, "
        "_SYS_IN_TARGET BIT NOT NULL DEFAULT 0;")
    sqls.append("ALTER TABLE NEW_BATCH ADD COLUMN _SYS_IN_INDEX INTEGER NOT NULL DEFAULT 0;")
    sqls.append("ALTER TABLE NEW_BATCH ADD COLUMN _SYS_IN_TARGET INTEGER NOT NULL DEFAULT 0;")
    for key, col, source in (("flag_index", "_SYS_IN_INDEX", "SYS_MASTER_INDEX"),
                             ("flag_target", "_SYS_IN_TARGET", TABLE)):
        pattern = re.compile(
            rf"UPDATE B SET {col} = 1\s+FROM #NEW_BATCH AS B\s+"
            rf"INNER JOIN {source} AS \w+ ON \w+\.SYS_HASH = B\.SYS_HASH;")
        assert pattern.search(statements[key]), (col, statements[key])
        sqls.append(f"UPDATE NEW_BATCH SET {col} = 1 WHERE SYS_HASH IN (SELECT SYS_HASH FROM {source});")
    sqls.append(statements["insert_main"].replace("#NEW_BATCH", "NEW_BATCH"))
    sqls.append(statements["insert_index"].replace("#NEW_BATCH", "NEW_BATCH"))
    return sqls


def run_new(conn):
    added = 0
    for sql in to_sqlite(build_deploy_sql(TABLE, COLS, STAGING)):
        cur = conn.execute(sql)
        if sql.lstrip().upper().startswith("INSERT INTO " + TABLE.upper()):
            added = cur.rowcount
    conn.commit()
    return added


def snapshot(conn):
    target = sorted(conn.execute(f"SELECT A, SYS_HASH FROM {TABLE}").fetchall(), key=str)
    index = sorted(r[0] for r in conn.execute("SELECT SYS_HASH FROM SYS_MASTER_INDEX").fetchall())
    return target, index


def scenario(seed_hashes, target_rows, staging_rows):
    old = fresh_db(); seed(old, seed_hashes, target_rows, staging_rows)
    new = fresh_db(); seed(new, seed_hashes, target_rows, staging_rows)
    added_old = run_old(old)
    added_new = run_new(new)
    assert added_old == added_new, (added_old, added_new)
    assert snapshot(old) == snapshot(new)
    return added_new


def test_mixed_cases_match_old_logic():
    # h1: في الفهرس والوجهة، h2: في الفهرس بس، h3: في الوجهة بس (مش في الفهرس)، h4/h5: جديد
    added = scenario(
        seed_hashes=["h1", "h2"],
        target_rows=[("a1", "h1"), ("a3", "h3")],
        staging_rows=[("a1", "h1"), ("a2", "h2"), ("a3", "h3"), ("a4", "h4"), ("a4", "h4"), ("a5", "h5")],
    )
    assert added == 2  # h4 (مرة واحدة بعد DISTINCT) و h5


def test_empty_batch_matches():
    assert scenario(["h1"], [("a1", "h1")], []) == 0


def test_duplicate_rows_inside_one_batch():
    added = scenario([], [], [("a", "h"), ("a", "h"), ("b", "h"), ("c", "k")])
    # DISTINCT على (A, SYS_HASH): التكرار الحرفي بيتشال، لكن a/h و b/h صفين مختلفين
    assert added == 3


def test_target_hash_not_in_index_is_still_added_to_index():
    conn_old = fresh_db(); conn_new = fresh_db()
    for conn in (conn_old, conn_new):
        seed(conn, ["h1"], [("a3", "h3")], [("a3", "h3")])
    run_old(conn_old); run_new(conn_new)
    assert snapshot(conn_old) == snapshot(conn_new)
    assert "h3" in snapshot(conn_new)[1]


def test_random_batches_match_old_logic():
    rng = random.Random(7)
    for _ in range(15):
        hashes = [f"h{i}" for i in range(12)]
        index_hashes = [h for h in hashes if rng.random() < 0.5]
        target_rows = [(f"a{h}", h) for h in hashes if rng.random() < 0.4]
        staging_rows = [(f"a{h}", h) for h in hashes if rng.random() < 0.6]
        staging_rows += staging_rows[:2]  # تكرار داخل الدفعة
        scenario(index_hashes, target_rows, staging_rows)
