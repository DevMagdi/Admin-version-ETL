"""_prepare_staging: إنشاء مرة واحدة، توسيع عند الحاجة، وTRUNCATE كل دفعة."""
import pandas as pd

from etl import ETLOrchestrator, STAGING_TABLE_PREFIX

STAGING = "TBL_STAGING_ABCD1234"


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class FakeConn:
    def __init__(self, existing):
        self.existing = existing  # {col: (type_name, chars_or_None)}
        self.statements = []

    def execute(self, stmt, params=None):
        text = str(stmt)
        self.statements.append(text)
        if "sys.columns" in text:
            rows = []
            for name, (type_name, chars) in self.existing.items():
                if chars is None:
                    max_length = -1
                elif type_name == "nvarchar":
                    max_length = chars * 2
                else:
                    max_length = chars
                rows.append((name, type_name, max_length))
            return FakeResult(rows)
        return FakeResult([])

    @property
    def sql(self):
        return "\n".join(self.statements)


def orch():
    o = object.__new__(ETLOrchestrator)
    o.staging_table = STAGING
    return o


def frame(width=3):
    return pd.DataFrame({
        "CBR": ["1"],
        "CNAME": ["x" * width],
        "SYS_HASH": ["a" * 32],
        "SYS_FOLDER": ["f"],
        "SYS_FILE": ["g"],
    })


def test_creates_table_when_missing():
    conn = FakeConn({})
    orch()._prepare_staging(conn, frame(), STAGING)
    assert f"CREATE TABLE {STAGING}" in conn.sql
    assert "TRUNCATE TABLE" not in conn.sql  # جدول جديد مش محتاج تفريغ


def test_same_schema_only_truncates():
    conn = FakeConn({
        "CBR": ("nvarchar", 400),
        "CNAME": ("nvarchar", 400),
        "SYS_HASH": ("char", 32),
        "SYS_FOLDER": ("nvarchar", 255),
        "SYS_FILE": ("nvarchar", 255),
    })
    orch()._prepare_staging(conn, frame(), STAGING)
    assert "CREATE TABLE" not in conn.sql
    assert "ALTER TABLE" not in conn.sql
    assert f"TRUNCATE TABLE {STAGING}" in conn.sql


def test_widens_column_when_batch_needs_more():
    conn = FakeConn({
        "CBR": ("nvarchar", 400),
        "CNAME": ("nvarchar", 400),
        "SYS_HASH": ("char", 32),
        "SYS_FOLDER": ("nvarchar", 255),
        "SYS_FILE": ("nvarchar", 255),
    })
    orch()._prepare_staging(conn, frame(width=900), STAGING)
    assert f"ALTER TABLE {STAGING} ALTER COLUMN [CNAME] NVARCHAR(900) NULL" in conn.sql
    assert f"TRUNCATE TABLE {STAGING}" in conn.sql


def test_rebuilds_when_hash_column_is_not_char32():
    """جدول staging قديم بـNVARCHAR(MAX) للهاش كان هيقتل استخدام الفهرس."""
    conn = FakeConn({
        "CBR": ("nvarchar", 400),
        "CNAME": ("nvarchar", 400),
        "SYS_HASH": ("nvarchar", None),
        "SYS_FOLDER": ("nvarchar", 255),
        "SYS_FILE": ("nvarchar", 255),
    })
    orch()._prepare_staging(conn, frame(), STAGING)
    assert f"DROP TABLE {STAGING}" in conn.sql
    assert f"CREATE TABLE {STAGING}" in conn.sql
    assert "[SYS_HASH] CHAR(32) NULL" in conn.sql


def test_rebuilds_when_columns_change():
    conn = FakeConn({"CBR": ("nvarchar", 400)})
    orch()._prepare_staging(conn, frame(), STAGING)
    assert f"DROP TABLE {STAGING}" in conn.sql
    assert f"CREATE TABLE {STAGING}" in conn.sql


def test_max_never_downgrades_to_fixed_length():
    conn = FakeConn({
        "CBR": ("nvarchar", 400),
        "CNAME": ("nvarchar", None),   # MAX أصلاً
        "SYS_HASH": ("char", 32),
        "SYS_FOLDER": ("nvarchar", 255),
        "SYS_FILE": ("nvarchar", 255),
    })
    orch()._prepare_staging(conn, frame(width=900), STAGING)
    assert "ALTER TABLE" not in conn.sql


class DropConn:
    def __init__(self):
        self.statements = []

    def execute(self, stmt, params=None):
        self.statements.append(str(stmt))
        return FakeResult([])


class FakeEngine:
    def __init__(self, conn):
        self.conn = conn
        self.engine = self

    def begin(self):
        conn = self.conn

        class Ctx:
            def __enter__(self):
                return conn

            def __exit__(self, *a):
                return False

        return Ctx()


def test_drop_staging_table_clears_state():
    o = orch()
    conn = DropConn()
    o.db = FakeEngine(conn)
    o._log = lambda m, level="INFO": None
    o._drop_staging_table()
    assert any(f"DROP TABLE {STAGING}" in s for s in conn.statements)
    assert o.staging_table is None


def test_drop_is_noop_without_a_staging_table():
    o = orch()
    o.staging_table = None
    o._drop_staging_table()  # ميفشلش ولا يعمل اتصال
