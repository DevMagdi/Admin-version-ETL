import urllib
from sqlalchemy import create_engine

class DatabaseEngine:
    # خلينا المتغيرات (user, password, logger) اختيارية بقيم افتراضية None
    def __init__(self, server, database, user=None, password=None, logger=None):
        self.server = server
        self.database = database
        self.user = user
        self.password = password
        self.logger = logger
        self.engine = self._create_engine()

    def _create_engine(self):
        try:
            driver = 'ODBC Driver 17 for SQL Server'

            # لو لوجر موجود استخدمه، لو لأ استخدم print
            log_func = self.logger.log if self.logger else print

            # لو اليوزر أو الباسورد فاضيين -> استخدم Windows Authentication
            if not self.user or not self.password:
                params = urllib.parse.quote_plus(
                    f"DRIVER={{{driver}}};SERVER={self.server};DATABASE={self.database};Trusted_Connection=yes;"
                )
                log_func(f"🔌 Connecting to {self.server} (Windows Auth)...")

            # لو فيه بيانات -> استخدم SQL Authentication
            else:
                params = urllib.parse.quote_plus(
                    f"DRIVER={{{driver}}};SERVER={self.server};DATABASE={self.database};UID={self.user};PWD={self.password};"
                )
                log_func(f"🔌 Connecting to {self.server} (SQL Auth)...")

            conn_str = f"mssql+pyodbc:///?odbc_connect={params}"

            engine = create_engine(conn_str, fast_executemany=True)

            # اختبار الاتصال
            with engine.connect() as conn:
                pass

            #log_func("✅ Database Connected Successfully.")
            return engine

        except Exception as e:
            # لو اللوجر موجود سجل الخطأ
            if self.logger:
                self.logger.log(f"❌ DB Connection Error: {e}", "ERROR")
            raise e