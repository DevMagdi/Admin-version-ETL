"""خريطة الأعمدة: بتتبني من كل الملفات، والملف اللي مش متطابق بيطلع تحذير."""
import openpyxl

from etl import ETLOrchestrator


class FakeScalar:
    def __init__(self, value):
        self.value = value

    def scalar(self):
        return self.value


class FakeConn:
    def __init__(self):
        self.statements = []

    def execute(self, stmt, params=None):
        self.statements.append(str(stmt))
        return FakeScalar(1)  # الجدول فيه صفوف -> يتخطى صف الترويسة العربي


class FakeEngine:
    def __init__(self):
        self.conn = FakeConn()

    def begin(self):
        conn = self.conn

        class Ctx:
            def __enter__(self):
                return conn

            def __exit__(self, *a):
                return False

        return Ctx()


class FakeLogger:
    def __init__(self):
        self.messages = []

    def log(self, message, type="INFO", indent=0):
        self.messages.append((type, message))


def make_book(path, header_en, header_ar=("رقم", "اسم", "مبلغ")):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(list(header_ar))
    ws.append(list(header_en))
    ws.append([1, "x", 2])
    wb.save(path)
    return str(path)


def make_orch(root):
    orch = object.__new__(ETLOrchestrator)
    orch.root_folder = root
    orch.global_schema_map = {}
    orch.table_name = ""
    orch.logger = FakeLogger()
    orch.db = type("DB", (), {"engine": FakeEngine()})()
    orch._log = lambda msg, level="INFO": orch.logger.messages.append((level, msg))
    orch._warned_unknown_cols = set()
    orch.rows_dropped = 0
    return orch


def test_schema_map_reads_every_file(tmp_path):
    for i in range(3):
        make_book(tmp_path / f"a{i}.xlsx", ["CBR", "CNAME", "CAMT"])
    # أعمدة موجودة في آخر ملفين بس (اللي عينة 3 ملفات كانت هتضيعها)
    make_book(tmp_path / "late1.xlsx", ["CBR", "CXYZ", "CLATE"])
    make_book(tmp_path / "late2.xlsx", ["CNEW", "CXYZ"])
    orch = make_orch(str(tmp_path))
    assert orch._phase_1_global_scan() is True
    for col in ("CBR", "CNAME", "CAMT", "CXYZ", "CLATE", "CNEW"):
        assert col in orch.global_schema_map, col


def test_master_table_index_is_created_if_missing(tmp_path):
    make_book(tmp_path / "a.xlsx", ["CBR", "CNAME"])
    orch = make_orch(str(tmp_path))
    orch._phase_1_global_scan()
    statements = orch.db.engine.conn.statements
    sql = "\n".join(statements)
    assert "IF NOT EXISTS (SELECT 1 FROM sys.indexes" in sql
    assert "CREATE INDEX IDX_" in sql


def test_create_table_and_create_index_are_separate_statements(tmp_path):
    """نفس قاعدة SQL Server: مش بنخلط CREATE TABLE وCREATE INDEX في استدعاء واحد."""
    make_book(tmp_path / "a.xlsx", ["CBR", "CNAME"])
    orch = make_orch(str(tmp_path))
    orch._phase_1_global_scan()
    statements = orch.db.engine.conn.statements
    table_stmt = [s for s in statements if "CREATE TABLE" in s]
    index_stmt = [s for s in statements if "CREATE INDEX" in s]
    assert len(table_stmt) == 1 and len(index_stmt) == 1
    assert table_stmt[0] is not index_stmt[0]
    assert "CREATE INDEX" not in table_stmt[0]


def test_no_valid_columns_warns_and_counts_dropped_rows(tmp_path):
    import pandas as pd

    orch = make_orch(str(tmp_path))
    df = pd.DataFrame({"FOO": ["1", "2", "3"], "BAR": ["a", "b", "c"]})
    orch._warn_no_valid_columns("file.xlsx", df)
    orch._warn_no_valid_columns("file.xlsx", df)  # التحذير مرة واحدة
    warnings = [m for level, m in orch.logger.messages if level == "WARNING"]
    assert len(warnings) == 1
    assert "No column in file.xlsx matches the schema" in warnings[0]
    assert "3 rows skipped" in warnings[0]
    assert orch.rows_dropped == 6
