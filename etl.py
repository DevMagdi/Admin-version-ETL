import os
import shutil
import uuid
import threading
import time
import datetime
import gc
import re

import pandas as pd
import numpy as np
import hashlib
import warnings

from sqlalchemy import text, event
from sqlalchemy.types import NVARCHAR, CHAR
from sqlalchemy.dialects import mssql as _mssql
from utils import EnterpriseLogger, DataProcessor
from database import DatabaseEngine

try:
    from config import SystemConfig
    READ_EXTRA_SHEETS = bool(getattr(SystemConfig, "READ_EXTRA_SHEETS", False))
except Exception:  # config مش متاح (اختبارات/سكربت)
    SystemConfig = None
    READ_EXTRA_SHEETS = False

_MSSQL_DIALECT = _mssql.dialect()

warnings.filterwarnings("ignore")

# ---------------------------------------------------------------------------
# فصل الأسماء المتلزقة (نفس منطق ETL الأصلي بالحرف - بس الـpatterns بتتبني مرة واحدة)
# ---------------------------------------------------------------------------
NAMES_TO_SPLIT_AFTER = [

        "منة", "علا", "منى", "سهى", "نهى", "مها", "رشا", "دنا", "جنا", "حلا",

        "منال", "جمال", "كمال", "نوال", "هلال", "دلال", "امال", "بلال", "جلال",

        "طلال", "نضال", "نهال", "ابتهال", "عبدالعال", "مثال", "وصال",

        "طلب", "حسن", "رابح", "اسماعيل", "كريم", "يامن", "سيف", "يحيي",

        "يوسف", "ابراهيم", "احمد", "محمد", "محمود", "مصطفى", "علي", "عبدالرحمن",

        "حسين", "سعيد", "عبدالله", "عبدالمنعم", "حساب", "خديجه", "فاطمه",

        "نسرين", "رضوان", "سهيله", "مروه", "تسنيم", "نادر",

        "عارف", "السايح", "عزب", "الفاتح", "رضوى", "عثمان", "حبيبه", "ياسين",

        "همام", "جنه", "اريج", "مرفت", "ساميه", "لطفى", "نفيسه", "سندس", "امام",

        "عبدالحكم", "صالح", "عبده", "رقيه", "منار", "مهاب", "كرم", "ياسمين",

        "فؤاد", "نصره", "سنا", "اسامه", "نجاه", "سيلفيا", "روضه", "منه الله",

        "الهام", "مريم", "صباح", "سلسبيل", "شحاته", "فهمى", "مياده", "قاصر",

        "تبرع", "اسراء", "فيفى", "كاشف", "سالم", "كنزى", "رباب", "اياد", "دنيا",

        "ريناد", "صهيب", "عاطف", "خلف", "طايع", "شاهين", "فضل", "فيروز", "شيرين",

        "نيفين", "امتثال", "عزه", "عبدالفتاح", "عليه", "خليل", "فاروق", "صلاح",

        "عبدالوهاب", "عبدالسلام", "عبدالمنعم", "عبدالعظيم", "عبدالغفار", "عبدالباقي",

        "عبدالخالق", "عبدالرحيم", "عبدالرحمن", "عبدالله", "عبدالعزيز", "عبدالقادر",

        "عبدالمجيد", "عبدالحليم", "عبدالحميد", "عبدالرزاق", "عبداللطيف", "عبدالمعطي",

        "عبدالهادي", "عبدالواحد", "عبدالصبور", "عبدالحكيم", "عبدالحفيظ", "عبدالمقصود",

        "طاهر", "اسلام", "وليد", "ياسر", "عمرو", "عمر", "السيد", "عادل", "طارق",

        "ماجد", "سامح", "ايهاب", "هاني", "هشام", "وائل", "رامي", "مجدي",

        "عصام", "جابر", "حامد", "رمضان", "شعبان", "عيد", "سليمان", "يحيى", "امين",

        "رزق", "منصور", "علاء", "عماد", "ممدوح", "حمدي", "حلمي", "رضا", "رجب",

        "عزت", "عوض", "فوزي", "فكري", "ايمن", "ادهم", "اكرم", "انور",

        "امير", "محسن", "مختار", "مدحت", "مراد", "مرسي", "معتز", "منتصر", "محفوظ",

        "مؤمن", "خالد", "زكريا", "طه", "سعد", "فرج", "نبيل", "حازم", "حسام", "جاد",

        "الدين", "سيد", "حافظ", "غريب", "مروان", "مازن", "فخرى", "نوير", "تامر",

        "هالة", "سارة", "نادية", "ايمان", "اسماء", "امينة", "عائشة", "زينب",

        "هدى", "وفاء", "حنان", "دعاء", "شيماء", "رانيا", "عبير", "داليا", "دينا",

        "ريهام", "غادة", "بسنت", "ايه", "جهاد", "منةالله", "سندس", "نورهان",

        "ساره", "رنا", "بسمه", "نجلاء", "هانم", "نادين", "رياب", "هدير",

        "هبه", "رحمه", "سوسن", "رابحه", "عين", "نوران", "ريتال", "ريماس"

    ]

NAMES_TO_SPLIT_AFTER.sort(key=len, reverse=True)

PATTERN_AFTER = r'(' + '|'.join(map(re.escape, NAMES_TO_SPLIT_AFTER)) + r')(?=[^\s:،\.])'

NAMES_TO_SPLIT_BEFORE = [

        "يوسف", "ابراهيم", "احمد", "محمد", "محمود", "مصطفى", "علي", "على", "السيد",

        "عبدالرحمن", "حسين", "حسنين", "عبدالله", "عبدالمنعم", "اسماعيل", "فرحات", "عثمان",

        "عرفات", "عبدالمطلب", "ابوالحسن", "الزغبى", "بشارى", "الجمال", "عبدالتواب",

        "بدوي", "زكي", "نصار", "مغربي", "بهنساوي", "عطية", "النيل", "السمان",

        "يونس", "ياقوت", "الجندي", "بدران", "حافظ", "غانم", "ابوجبل", "ابوالنيل",

        "ابوغانم", "راضي", "جاد", "وهبة", "ناصف", "بركات", "بكري", "بيومي", "توفيق",

        "ثابت", "جودة", "حجازي", "حرب", "حسني", "حقي", "حماد", "حمدان", "حنفي",

        "حيدر", "خيري", "درويش", "دياب", "راشد", "راغب", "رأفت", "رمزي", "زهران",

        "زيدان", "زاهر", "سرور", "سرحان", "سلطان", "سلامة", "سليم", "شادي", "شاهين",

        "شفيق", "شكري", "شلبي", "شوقي", "صادق", "صقر", "ضاحي", "طايل", "طلعت",

        "طلبة", "ظريف", "عامر", "عاشور", "عباس", "عدلي", "عربي", "عزام", "عزيز",

        "عساف", "عفيفي", "علام", "عليوة", "عمار", "عنتر", "عيسى", "غالي", "غريب",

        "فؤاد", "فايز", "فهمي", "قاسم", "قرني", "قنديل", "كامل", "كرم", "كريم",

        "لطفي", "لطفى", "لمعي", "لبيب", "ماهر", "مبارك", "متولي", "مخيمر", "مرعي", "مسعد",

        "مسلم", "مشرف", "مصباح", "مصلح", "مطاوع", "مظهر", "معوض", "مكرم", "مكي",

        "منير", "موسى", "ناجى", "نافع", "نحاس", "نديم", "نصر", "نصي", "نظمي", "نعيم",

        "هاشم", "هلال", "هيكل", "وصفي", "وطني", "وفيق", "وهبي", "يعقوب",

        "السنوسى", "السنوسي", "المتولى", "المتولي", "خلف", "خطيب", "موافي",

        "صالح", "غراب", "مهدى", "مهدي", "عادل", "طارق", "عيسى",

        "سعيد", "طلب", "حسن", "هنداوي", "الشرقاوي", "الشهاوي", "عصام"

    ]

NAMES_TO_SPLIT_BEFORE.sort(key=len, reverse=True)

PATTERN_BEFORE = (r'(?<!\s)(?<!\u0627\u0644)(?<!\u0639\u0628\u062f)(?<!\u0627\u0628\u0648)('
                  + '|'.join(map(re.escape, NAMES_TO_SPLIT_BEFORE)) + r')')


def separate_stuck_names(text):

    if not text:
        return text

    text = str(text)

    text = re.sub(r'\s+', ' ', text).strip()

    text = re.sub(r'(?<!\w)(ق|م)\s*(?=/|تبرع)', r'\1 ', text)

    text = re.sub(r'/\s*(ق|م)\s*تبرع', r'/ \1 تبرع', text)

    text = re.sub(r'(تبرع)\s*(من)([ا-ي])', r'\1 \2 \3', text)

    text = re.sub(r'([ا-ي]|^)\s*ا\s+([ا-ي]{3})(?=\s|/|:|$)', r'\1 ا\2', text)

    text = re.sub(r'(ة|ى)\s*ا\s+([ا-ي]{3})(?=\s|/|:|$)', r'\1 ا\2', text)

    text = re.sub(r'\s+', ' ', text).strip()

    text = re.sub(r'\b([ا-ي]+)\s+(ة|ى)\b', r'\1\2', text)

    text = re.sub(r'منهالله', 'منه الله', text)

    text = re.sub(r'عبد\s+الله', 'عبدالله', text)

    text = re.sub(r'عبد\s+ال([ا-ي])', r'عبدال\1', text)




    text = re.sub(PATTERN_AFTER, r'\1 ', text)




    text = re.sub(PATTERN_BEFORE, r' \1', text)

    text = re.sub(r'/', ' / ', text)

    text = re.sub(r':', ' : ', text)

    text = re.sub(r'\s+/\s+', ' / ', text)

    text = re.sub(r'(تبرع)', r' \1 ', text)

    text = re.sub(r'(قاصر)', r' \1', text)

    text = re.sub(r'(?<!\s)ال\s+([ا-ي])', r'ال\1', text)

    text = re.sub(r'\s+/\s+ق\s+', ' / ق ', text)

    return re.sub(r'\s+', ' ', text).strip()

def fix_and_split(text):

    if pd.isna(text) or str(text).strip() == '': return text

    original_text = str(text)

    if re.search(r'[\u0600-\u06FF]', original_text):
        return separate_stuck_names(original_text)

    decoded_text = original_text

    try:

        try:

            raw_bytes = original_text.encode('latin1')

        except:

            raw_bytes = original_text.encode('cp1252')

        candidate = raw_bytes.decode('cp1256')

        if re.search(r'[\u0600-\u06FF]', candidate):
            decoded_text = candidate

    except:

        pass

    if re.search(r'[\u0600-\u06FF]', decoded_text):
        return separate_stuck_names(decoded_text)

    return decoded_text


def fix_name_column(series):
    """يطبّق fix_and_split على عمود كامل، وبحساب كل قيمة متكررة مرة واحدة بس.
    النتيجة مطابقة لـseries.map(fix_and_split) بالحرف (الدالة نقية)."""
    if len(series) == 0:
        return series
    try:
        uniques = series.unique()
    except Exception:
        return series.map(fix_and_split)
    mapping = {}
    for value in uniques:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            continue
        mapping[value] = fix_and_split(value)
    result = series.map(mapping)
    # القيم الفاضية تفضل زي ما هي بالظبط (None يفضل None، NaN يفضل NaN)
    missing = series.isna()
    if bool(missing.any()):
        result = result.where(~missing, series)
    return result


def columns_needing_name_fix(df):
    """الأعمدة اللي فيها أي حرف مش ASCII (عربي أو نص متشفر غلط).
    أي عمود إنجليزي/أرقام/تواريخ بيسيبه زي ما هو — نفس نتيجة المعالجة بالحرف."""
    cols = []
    for col in df.columns:
        try:
            mask = df[col].str.contains(r'[^\x00-\x7F]', regex=True, na=False)
        except (AttributeError, TypeError, ValueError):
            # عمود مش نصي (أرقام/تواريخ): نعالجه زي القديم بالظبط بدل ما نتجاهله
            cols.append(col)
            continue
        if bool(mask.any()):
            cols.append(col)
    return cols


# ---------------------------------------------------------------------------
# ثوابت الأداء (Pure helpers - قابلة للاختبار بدون SQL Server)
# ---------------------------------------------------------------------------
STAGING_TABLE_PREFIX = "TBL_STAGING_"


def new_staging_table_name():
    """اسم فريد لجدول الـstaging لكل عملية استيراد.
    كل run ليه جدوله، فمفيش خلط دفعات بين مستخدمين شغالين في نفس الوقت."""
    return STAGING_TABLE_PREFIX + uuid.uuid4().hex[:8].upper()
BATCH_TEMP_TABLE = "#NEW_BATCH"
STAGING_MIN_LEN = 400          # أقل طول NVARCHAR لعمود عادي في الـstaging
STAGING_MAX_LEN = 4000         # فوق كده العمود يبقى NVARCHAR(MAX)
HEADER_SCAN_ROWS = 20          # عدد الصفوف اللي بندور فيها على الترويسة


def clean_header(val):
    """تنظيف اسم العمود بنفس منطق ETL الأصلي."""
    if val is None:
        return "UNK"
    try:
        if pd.isna(val) or str(val).strip() == "":
            return "UNK"
    except (TypeError, ValueError):
        pass
    clean = re.sub(r'[^\w]+', '_', str(val).strip())
    return clean.strip('_') or "UNK"


def find_header_row(rows, known_cols, max_scan=HEADER_SCAN_ROWS):
    """أول صف فيه عمود معروف من الـschema -> (رقم الصف, أسماء الأعمدة المنظفة).
    لو مفيش: (-1, None)."""
    for r, row in enumerate(rows[:max_scan]):
        cleaned = [clean_header(x) for x in row]
        if set(cleaned).intersection(known_cols):
            return r, cleaned
    return -1, None


def sheet_header_matches_schema(rows, known_cols, max_scan=HEADER_SCAN_ROWS):
    """الشيت الإضافي بيتقرا بس لو ترويسته كلها أعمدة معروفة (مش شيت Summary مثلاً)."""
    index, cols = find_header_row(rows, known_cols, max_scan)
    if index < 0:
        return False
    names = [c for c in cols if c != "UNK"]
    return bool(names) and all(c in known_cols for c in names)


def sheet_has_known_header(rows, known_cols, max_scan=HEADER_SCAN_ROWS):
    """هل الشيت ده ترويسته فيها عمود واحد على الأقل من الـschema المعروف؟
    rows: أي عدد من الصفوف الأولى (list of list)."""
    if not known_cols:
        return False
    for row in rows[:max_scan]:
        for cell in row:
            if clean_header(cell) in known_cols:
                return True
    return False


def _column_max_len(series):
    """أطول قيمة فعلية في العمود (بالحروف، مش بايت)."""
    if len(series) == 0:
        return 0
    values = series.astype(str)
    lengths = values.str.len()
    longest = lengths.max()
    if pd.isna(longest):
        return 0
    return int(longest)


def build_staging_dtypes(df, min_len=STAGING_MIN_LEN, max_len=STAGING_MAX_LEN):
    """أنواع أعمدة جدول الـstaging.

    SYS_HASH -> CHAR(32)   (زي جدول الوجهة بالظبط عشان المقارنة تستخدم الفهرس)
    SYS_FOLDER/SYS_FILE -> NVARCHAR(255)
    باقي الأعمدة -> NVARCHAR(أطول قيمة فعلية في الدفعة، بين min_len و max_len)
                    ولو أطول من max_len يبقى NVARCHAR(MAX).
    """
    dtypes = {}
    for col in df.columns:
        upper = str(col).upper()
        if upper == "SYS_HASH":
            dtypes[col] = CHAR(32)
        elif upper in ("SYS_FOLDER", "SYS_FILE"):
            dtypes[col] = NVARCHAR(255)
        elif upper == "SYS_CREATED":
            dtypes[col] = NVARCHAR(19)
        else:
            longest = _column_max_len(df[col])
            if longest > max_len:
                dtypes[col] = NVARCHAR(None)
            else:
                dtypes[col] = NVARCHAR(max(min_len, longest))
    return dtypes


def md5_hexdigests(values):
    """MD5 (hex, 32 حرف) على كل قيمة. نفس صيغة الكود القديم بالحرف."""
    md5 = hashlib.md5
    return [md5(v).hexdigest() for v in values]


def compute_row_hashes(df):
    """هاش الصف كامل: نفس منطق الـETL الأصلي (strip + upper + شيل .0 + دمج + MD5)."""
    str_sum = df.astype(str).apply(
        lambda x: x.str.strip().str.upper().str.replace(r'\.0$', '', regex=True)
    ).sum(axis=1).str.encode('utf-8')
    return pd.Series(md5_hexdigests(str_sum.tolist()), index=df.index, dtype=object)


def _cell_to_str(value):
    """تحويل خلية خام (calamine/openpyxl) لنفس اللي pandas بـdtype=str بترجعه."""
    if value is None:
        return np.nan
    if isinstance(value, str):
        return value if value != "" else np.nan
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, datetime.datetime):
        return str(value)
    if isinstance(value, datetime.date):
        return str(datetime.datetime(value.year, value.month, value.day))
    if isinstance(value, float):
        # pandas (calamine) بيرجع الأرقام الصحيحة كـint: 1.0 -> "1"، و1e20 -> كل أرقامها
        if value.is_integer():
            return str(int(value))  # -0.0 -> "0"، و1e20 -> كل أرقامها
        return str(value)
    if isinstance(value, int):
        return str(value)
    return str(value)


# نفس قايمة الـNA الافتراضية في pandas: الخلية اللي فيها النص ده بتتحول NULL
PANDAS_NA_VALUES = frozenset({
    "", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan",
    "1.#IND", "1.#QNAN", "<NA>", "N/A", "NA", "NULL", "NaN", "None", "n/a", "nan", "null",
})


def rows_to_frame(rows):
    """بناء DataFrame من صفوف خام بنفس شكل pd.read_excel(dtype=str, header=None)."""
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, dtype=object)
    try:
        df = df.map(_cell_to_str)
    except AttributeError:  # pandas < 2.1
        df = df.applymap(_cell_to_str)
    # نصوص الـNA بتاعة pandas -> NaN (زي pd.read_excel بالظبط)
    for col in df.columns:
        try:
            mask = df[col].isin(PANDAS_NA_VALUES)
        except TypeError:
            continue
        if bool(mask.any()):
            df.loc[mask, col] = np.nan
    return df


def quote_ident(name):
    """تأمين اسم عمود داخل أقواس مربعة."""
    return "[" + str(name).replace("]", "]]") + "]"


def execute_deploy(conn, deploy):
    """ينفّذ جمل النشر بالترتيب، وكل جملة DDL/DML في استدعاء منفصل على نفس الاتصال.

    ليه منفصلين: SQL Server بيكومبايل الـbatch كله قبل ما ينفّذ، فالـALTER TABLE
    والـUPDATE اللي بيستخدم العمود الجديد لازم يكونوا في استدعاءين (وإلا
    Invalid column name). وكلهم على نفس الاتصال عشان #NEW_BATCH موجود.
    """
    conn.execute(text(deploy["reset"]))
    conn.execute(text(deploy["scan"]))
    conn.execute(text(deploy["add_columns"]))
    conn.execute(text(deploy["flag_index"]))
    conn.execute(text(deploy["flag_target"]))
    result = conn.execute(text(deploy["insert_main"]))
    added = result.rowcount if result.rowcount is not None and result.rowcount >= 0 else 0
    conn.execute(text(deploy["insert_index"]))
    conn.execute(text(deploy["cleanup"]))
    return added


def _type_signature(sql_type):
    """(اسم النوع, عدد الحروف أو None لـMAX) من نوع SQLAlchemy."""
    name = type(sql_type).__name__.upper()
    length = getattr(sql_type, "length", None)
    if name == "CHAR":
        return "char", (int(length) if length else None)
    return "nvarchar", (None if length is None else int(length))


def build_staging_sql(df_final, staging_table):
    """جملة إنشاء جدول الـstaging بأنواع محددة (مرة واحدة)."""
    dtypes = build_staging_dtypes(df_final)
    cols = []
    for col, sql_type in dtypes.items():
        cols.append(f"{quote_ident(col)} {sql_type.compile(dialect=_MSSQL_DIALECT)} NULL")
    return f"CREATE TABLE {staging_table} (\n    " + ",\n    ".join(cols) + "\n);"


def build_deploy_sql(table_name, cols_list_str, staging_table,
                     batch_temp_table=BATCH_TEMP_TABLE):
    """جمل النشر: مسحة واحدة على الـstaging -> جدول مؤقت -> عد + نشر + فهرس.

    المقارنة بقت M.SYS_HASH = S.SYS_HASH مباشرة (بدون LTRIM/RTRIM) عشان
    SYS_MASTER_INDEX.SYS_HASH (PK) و SYS_HASH في جدول الوجهة يستخدموا الفهرس.
    """
    temp = batch_temp_table
    return {
        "reset": (
            f"IF OBJECT_ID('tempdb..{temp}') IS NOT NULL DROP TABLE {temp};"
        ),
        # مسحة واحدة على الـstaging: DISTINCT + تحميل في جدول مؤقت
        "scan": (
            f"SELECT DISTINCT {cols_list_str}\n"
            f"INTO {temp}\n"
            f"FROM {staging_table};"
        ),
        # ⚠️ SQL Server بيكومبايل الدفعة كلها قبل التنفيذ، فالـALTER لازم يكون في
        # استدعاء لوحده قبل الـUPDATE اللي بيستخدم العمود الجديد (وإلا 207 Invalid column)
        "add_columns": (
            f"ALTER TABLE {temp} ADD _SYS_IN_INDEX BIT NOT NULL DEFAULT 0, "
            f"_SYS_IN_TARGET BIT NOT NULL DEFAULT 0;"
        ),
        "flag_index": (
            f"UPDATE B SET _SYS_IN_INDEX = 1\n"
            f"FROM {temp} AS B\n"
            f"INNER JOIN SYS_MASTER_INDEX AS M ON M.SYS_HASH = B.SYS_HASH;"
        ),
        "flag_target": (
            f"UPDATE B SET _SYS_IN_TARGET = 1\n"
            f"FROM {temp} AS B\n"
            f"INNER JOIN {table_name} AS T ON T.SYS_HASH = B.SYS_HASH;"
        ),
        "insert_main": (
            f"INSERT INTO {table_name} ({cols_list_str})\n"
            f"SELECT {cols_list_str} FROM {temp}\n"
            f"WHERE _SYS_IN_INDEX = 0 AND _SYS_IN_TARGET = 0;"
        ),
        "insert_index": (
            f"INSERT INTO SYS_MASTER_INDEX (SYS_HASH)\n"
            f"SELECT DISTINCT SYS_HASH FROM {temp}\n"
            f"WHERE _SYS_IN_INDEX = 0;"
        ),
        "cleanup": f"DROP TABLE {temp};",
    }


class ETLOrchestrator:
    def __init__(self, server, db, user, password, root_folder, gui_log_callback):
        self.logger = EnterpriseLogger(gui_log_callback)
        self.root_folder = root_folder

        # ومررهم للـ DatabaseEngine 👇
        self.db = DatabaseEngine(server, db, user, password, self.logger)

        self._enable_fast_execution(self.db.engine)

        self.global_schema_map = {}
        self.table_name = ""
        self.stop_event = threading.Event()
        self._warned_unknown_cols = set()
        self._current_sheet_key = None
        self.read_extra_sheets = READ_EXTRA_SHEETS
        self.rows_dropped = 0
        self.failed_files = 0
        self.rows_inserted_total = 0
        self.staging_table = None
        self._init_system_tables()
    # ---------------------------------------------------------
        # ---------------------------------------------------------
    # الدالة المساعدة للطباعة وتسجيل اللوج في ملف
    # ---------------------------------------------------------
    def _log(self, msg, level="INFO"):
        # 1. بيبعت الرسايل للشاشة (الواجهة)
        self.logger.log(msg)

        # 2. 🔥 التعديل الجديد: يكتب في ملف اللوج عشان العميل يلاقيه
        try:
            # نجيب مسار البرنامج الحالي عشان ملف اللوج ينزل جنب الـ exe
            log_path = os.path.join(os.getcwd(), "FibLogSystem.log")

            # نجيب الوقت الحالي
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # نفتح الملف ونضيف فيه السطر الجديد (a = append)
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[{timestamp}] [{level}] {msg}\n")
        except Exception as e:
            pass  # نتجاهل الخطأ لو مقدرش يكتب عشان ميوقفش البرنامج

    def _enable_fast_execution(self, engine):
        @event.listens_for(engine, "before_cursor_execute")
        def receive_before_cursor_execute(conn, cursor, statement, params, context, executemany):
            if executemany:
                cursor.fast_executemany = True

    def _init_system_tables(self):
        try:
            with self.db.engine.begin() as conn:
                # 1. إنشاء جدول الهاش (منع التكرار)
                conn.execute(text(
                    "IF OBJECT_ID('SYS_MASTER_INDEX', 'U') IS NULL CREATE TABLE SYS_MASTER_INDEX (SYS_HASH CHAR(32) PRIMARY KEY WITH (IGNORE_DUP_KEY = ON));"))

                # 2. إنشاء جدول اللوج (اللي كان ناقص)
                conn.execute(text("""
                    IF OBJECT_ID('SYS_FILES_LOG', 'U') IS NULL 
                    CREATE TABLE SYS_FILES_LOG (
                        ID INT IDENTITY(1,1) PRIMARY KEY, 
                        FILE_NAME NVARCHAR(255), 
                        ROW_COUNT INT, 
                        STATUS NVARCHAR(50), 
                        PROCESSED_AT DATETIME DEFAULT GETDATE()
                    );
                """))
        except Exception as e:
            print(f"Init Error: {e}")

    # ---------------------------------------------------------
    # جدول الـstaging الثابت: إنشاء مرة واحدة بأنواع محددة + TRUNCATE كل دفعة
    # ---------------------------------------------------------
    def _read_staging_columns(self, conn, staging_table):
        """أنواع أعمدة الـstaging الحالية: {col: (type_name, حروف أو None لـMAX)}"""
        rows = conn.execute(text("""
            SELECT c.name, t.name AS type_name, c.max_length
            FROM sys.columns AS c
            INNER JOIN sys.types AS t ON c.user_type_id = t.user_type_id
            WHERE c.object_id = OBJECT_ID(:tbl)
            ORDER BY c.column_id
        """), {"tbl": staging_table}).fetchall()
        result = {}
        for name, type_name, max_length in rows:
            type_name = (type_name or "").lower()
            if type_name in ("nvarchar", "nchar"):
                chars = None if max_length in (-1, None) else int(max_length) // 2
                result[name] = ("nvarchar", chars)
            elif type_name in ("varchar", "char"):
                chars = None if max_length in (-1, None) else int(max_length)
                result[name] = ("char", chars)
            else:
                result[name] = (type_name, None)
        return result

    def _prepare_staging(self, conn, df_final, staging_table):
        """يجهّز TBL_STAGING_TEMP مرة واحدة بأنواع محددة، ويعيد بناءه لو الأعمدة اتغيرت،
        ويوسّع أي عمود احتاج طول أكبر في الدفعة الحالية (بدل ما الدفعة تفشل بالـtruncate)."""
        desired = build_staging_dtypes(df_final)
        existing = self._read_staging_columns(conn, staging_table)

        rebuild = set(existing.keys()) != set(desired.keys())
        alters = []
        if not rebuild:
            for col, sql_type in desired.items():
                want_type, want_len = _type_signature(sql_type)
                have_type, have_len = existing[col]
                if have_type != want_type:
                    rebuild = True
                    break
                if want_len is None and have_len is not None:
                    rebuild = True          # عايزين MAX والموجود محدد
                    break
                if want_len is not None and have_len is not None and want_len > have_len:
                    alters.append((col, f"NVARCHAR({want_len})"))

        if rebuild:
            if existing:
                conn.execute(text(f"DROP TABLE {staging_table}"))
            conn.execute(text(build_staging_sql(df_final, staging_table)))
            return

        for col, sql_type in alters:
            conn.execute(text(f"ALTER TABLE {staging_table} ALTER COLUMN {quote_ident(col)} {sql_type} NULL"))
        conn.execute(text(f"TRUNCATE TABLE {staging_table}"))

    def _drop_staging_table(self):
        """يمسح جدول الـstaging بتاع الـrun (نجح أو فشل) عشان ميفضلش وراه زبالة."""
        table = self.staging_table
        if not table:
            return
        try:
            with self.db.engine.begin() as conn:
                conn.execute(text(f"IF OBJECT_ID('{table}', 'U') IS NOT NULL DROP TABLE {table}"))
        except Exception as e:
            self._log(f"⚠️ Could not drop staging table {table}: {e}", "WARNING")
        finally:
            self.staging_table = None

    def _mark_file_failed(self, fname, error):
        """ملف وقع: عدّه وفشّله بوضوح في اللوج (مش نسيبه يعدي كأنه نجح)."""
        self.failed_files += 1
        self._log(f"❌ File failed: {fname} — {error}", "ERROR")

    def _warn_no_valid_columns(self, fname, df_chunk):
        """ملف/شيت مفيهوش ولا عمود من الـschema: تحذير واضح + عدّاد للصفوف المترمية."""
        self.rows_dropped += len(df_chunk)
        key = ("no_valid_cols", fname, tuple(map(str, list(df_chunk.columns)[:5])))
        if key not in self._warned_unknown_cols:
            self._warned_unknown_cols.add(key)
            self._log(f"    ⚠️ No column in {fname} matches the schema — {len(df_chunk)} rows skipped. "
                      f"Header seen: {list(map(str, list(df_chunk.columns)[:10]))}", "WARNING")

    def _clean_header(self, val):
        return clean_header(val)

    def read_file_chunks(self, file_path, chunk_size=100000):
        ext = file_path.lower().split('.')[-1]

        # 1. Excel — قراءة متدرجة شيت ورا شيت (مش تحميل الملف كله)
        if ext in ['xlsx', 'xls', 'xlsm']:
            sheets = None
            try:
                sheets = self._open_excel_sheets(file_path)
            except Exception as e:
                self._log(f"⚠️ Streaming read failed for {os.path.basename(file_path)}: {e} — falling back to pd.read_excel",
                          "WARNING")
            if sheets is not None:
                for index, (sheet_name, rows_iter) in enumerate(sheets):
                    for chunk in self._chunk_sheet(rows_iter, sheet_name, index == 0, chunk_size, file_path):
                        yield chunk
                return

            # آخر حل: نفس السلوك القديم (تحميل الملف كله)
            self._current_sheet_key = (os.path.abspath(file_path), None)
            try:
                df = pd.read_excel(file_path, header=None, dtype=str, engine='calamine')
            except Exception:
                df = pd.read_excel(file_path, header=None, dtype=str)

            total_rows = len(df)
            if total_rows == 0: return
            for start in range(0, total_rows, chunk_size):
                time.sleep(0.01)
                yield df.iloc[start:start + chunk_size].copy()
            del df
            gc.collect()

        # 2. CSV
        elif ext == 'csv':
            self._current_sheet_key = (os.path.abspath(file_path), None)
            encodings = ['utf-8', 'utf-8-sig', 'cp1256', 'latin1']
            for enc in encodings:
                try:
                    # 🔥 التعديل: header=None (ده اللي هيمنع قراءة d,f,g كعناوين)
                    reader = pd.read_csv(file_path, header=None, chunksize=chunk_size, encoding=enc, dtype=str,
                                         on_bad_lines='skip')
                    for chunk in reader:
                        time.sleep(0.01)
                        yield chunk
                    break
                except:
                    continue
    # ---------------------------------------------------------
    # قراءة الإكسل بالتدريج (شيت ورا شيت) - calamine ثم openpyxl read_only
    # ---------------------------------------------------------
    def _close_workbook(self):
        workbook = getattr(self, "_open_workbook", None)
        if workbook is not None:
            try:
                workbook.close()
            except Exception:
                pass
            self._open_workbook = None

    def _open_excel_sheets(self, file_path):
        """يرجع [(sheet_name, rows_iterator)] مع الحفاظ على الـworkbook مفتوح."""
        self._close_workbook()
        try:
            from python_calamine import CalamineWorkbook
        except ImportError:
            CalamineWorkbook = None

        if CalamineWorkbook is not None:
            workbook = CalamineWorkbook.from_path(file_path)
            sheets = []
            for sheet_name in list(workbook.sheet_names):
                sheet = workbook.get_sheet_by_name(sheet_name)
                sheets.append((sheet_name, sheet.iter_rows()))
            self._open_workbook = workbook  # عشان نمنع الـGC يقفله
            return sheets

        # fallback: openpyxl read_only (مفيش تحميل كامل للملف في الذاكرة)
        import openpyxl
        workbook = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        self._open_workbook = workbook
        return [(name, workbook[name].iter_rows(values_only=True)) for name in workbook.sheetnames]

    def _chunk_sheet(self, rows_iter, sheet_name, is_first_sheet, chunk_size, file_path):
        """يقسّم صفوف الشيت لدفعات. الشيت الأول بيتقرا دايمًا زي الأول؛
        أي شيت تاني لازم ترويسته فيها عمود معروف من الـschema وإلا يتخطى بتحذير."""
        # مفتاح الشيت: بيخلّي run() يعيد كشف الترويسة لكل شيت جديد (مش لكل ملف بس)
        self._current_sheet_key = (os.path.abspath(file_path), sheet_name)

        head = []
        for row in rows_iter:
            head.append(list(row))
            if len(head) >= HEADER_SCAN_ROWS:
                break
        if not head:
            return

        known = set(self.global_schema_map.keys())
        if not is_first_sheet:
            # افتراضيًا الشيت الأول بس. الإضافية اختيارية (إعداد) وبشرط تطابق الترويسة،
            # عشان شيت زي Summary بنفس أسماء الأعمدة ميتستوردش كأنه حركات.
            if not self.read_extra_sheets:
                self._log(f"    ⏭️ Skipping extra sheet '{sheet_name}' in {os.path.basename(file_path)} "
                          f"(READ_EXTRA_SHEETS=0)", "WARNING")
                return
            if not sheet_header_matches_schema(head, known):
                self._log(f"    ⏭️ Skipping sheet '{sheet_name}' in {os.path.basename(file_path)}: "
                          f"header does not match the schema", "WARNING")
                return

        buffer = list(head)
        row_count = 0
        for row in rows_iter:
            buffer.append(list(row))
            if len(buffer) >= chunk_size:
                row_count += len(buffer)
                yield rows_to_frame(buffer)
                buffer = []
        if buffer:
            row_count += len(buffer)
            yield rows_to_frame(buffer)
        self._log(f"    📄 Sheet '{sheet_name}': {row_count} rows")

    # ---------------------------------------------------------
    # القارئ الموحد
    # ---------------------------------------------------------
    def _read_file_unified(self, file_path, nrows=None, skiprows=None, header=None):
        ext = file_path.lower().split('.')[-1]
        try:
            if ext in ['xlsx', 'xls', 'xlsm']:
                eng = 'openpyxl' if ext != 'xls' else 'xlrd'
                return pd.read_excel(file_path, nrows=nrows, skiprows=skiprows, header=header,
                                     dtype=str, keep_default_na=False, engine=eng)
            elif ext == 'csv':
                encodings = ['utf-8', 'utf-8-sig', 'cp1256', 'latin1']
                for enc in encodings:
                    try:
                        return pd.read_csv(file_path, nrows=nrows, skiprows=skiprows, header=header,
                                           encoding=enc, dtype=str, keep_default_na=False, on_bad_lines='skip')
                    except:
                        continue
                return pd.DataFrame()
            else:
                return pd.DataFrame()
        except Exception as e:
            return pd.DataFrame()

    # ---------------------------------------------------------
    # المرحلة 1: المسح الشامل
    # ---------------------------------------------------------
    def _collect_data_files(self):
        """كل ملفات البيانات تحت الفولدر (مرتبة لضمان ثبات الترتيب)."""
        all_files = []
        for root, dirs, files in os.walk(self.root_folder):
            for f in files:
                if f.lower().endswith(('.xlsx', '.xls', '.csv')) and not f.startswith('~$'):
                    all_files.append(os.path.join(root, f))
        return sorted(all_files)

    def _phase_1_global_scan(self, all_files=None):
        """بناء خريطة الأعمدة (عربي/إنجليزي/داتابيز) مرة واحدة على مستوى الـrun.
        الستراكشر ثابت بين الملفات، فبنقرا الترويسة من عدد صغير من الملفات بس
        بدل ما نفتح كل ملف — ده اللي كان بيكلف وقت قبل كل استيراد."""
        if all_files is None:
            all_files = self._collect_data_files()

        if not all_files:
            self.logger.log("❌ No files found!", "ERROR")
            return False

        self.logger.log(f"🔍 PHASE 1: Schema scan (first rows of all {len(all_files)} file(s))...")

        files_scanned = 0
        for f_path in all_files:
            try:
                df_head = self._read_file_head(f_path, nrows=2)
                if len(df_head) < 2: continue

                row_0 = df_head.iloc[0].tolist()
                row_1 = df_head.iloc[1].tolist()

                text_0 = "".join([str(x) for x in row_0])
                text_1 = "".join([str(x) for x in row_1])

                if len(re.findall(r'[a-zA-Z]', text_1)) > len(re.findall(r'[a-zA-Z]', text_0)):
                    cols_en = row_1
                    cols_ar = row_0
                else:
                    cols_en = row_0
                    cols_ar = row_1

                for i, en_col in enumerate(cols_en):
                    clean_en = self._clean_header(en_col)
                    ar_val = str(cols_ar[i]).strip() if i < len(cols_ar) else ""
                    if clean_en not in self.global_schema_map:
                        self.global_schema_map[clean_en] = ar_val

                files_scanned += 1
            except Exception:
                continue

        if not self.global_schema_map:
            self.logger.log("❌ Could not detect schema from any file.", "ERROR")
            return False

        folder_clean = re.sub(r'[^\w]+', '_', os.path.basename(self.root_folder))
        self.table_name = f"TBL_{folder_clean}"

        sorted_en_cols = sorted(list(self.global_schema_map.keys()))

        self.logger.log(f"🔨 Creating Master Table: {self.table_name} with {len(sorted_en_cols)} columns.")

        cols_sql = [f"[{c}] NVARCHAR(MAX)" for c in sorted_en_cols]
        cols_sql.extend([
            "[SYS_FOLDER] NVARCHAR(255)",
            "[SYS_FILE] NVARCHAR(255)",
            "[SYS_CREATED] DATETIME DEFAULT GETDATE()",
            "[SYS_HASH] CHAR(32)",
            "[SYS_ID] INT IDENTITY(1,1) PRIMARY KEY"
        ])

        index_name = f"IDX_{self.table_name}_HASH"
        # جملتين منفصلتين: SQL Server بيكومبايل الـbatch كله، فمش بنخلط DDL ببعضه
        create_table_sql = f"""
        IF OBJECT_ID('{self.table_name}', 'U') IS NULL
        BEGIN
            CREATE TABLE {self.table_name} ( {', '.join(cols_sql)} );
        END
        """
        create_index_sql = f"""
        IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = '{index_name}' AND object_id = OBJECT_ID('{self.table_name}'))
        BEGIN
            CREATE INDEX {index_name} ON {self.table_name}(SYS_HASH);
        END
        """

        with self.db.engine.begin() as conn:
            conn.execute(text(create_table_sql))
            conn.execute(text(create_index_sql))

            check_sql = text(f"SELECT COUNT(*) FROM {self.table_name}")
            count = conn.execute(check_sql).scalar()

            if count == 0:
                self.logger.log("   🎨 Inserting Arabic Header Row (Decor)...", indent=2)
                ar_row_values = []
                for en_col in sorted_en_cols:
                    ar_row_values.append(self.global_schema_map.get(en_col, ""))

                df_ar = pd.DataFrame([ar_row_values], columns=sorted_en_cols)
                df_ar['SYS_HASH'] = "HEADER_DECOR_ARABIC_ONLY"
                df_ar['SYS_FOLDER'] = "SYSTEM"
                df_ar['SYS_FILE'] = "HEADER"

                df_ar.to_sql(self.table_name, conn, if_exists='append', index=False)

        return True

    # ---------------------------------------------------------
    # الدالة الناقصة (حطها قبل def run مباشرة)
    # ---------------------------------------------------------
    def check_if_file_processed(self, filename):
        try:
            with self.db.engine.connect() as conn:
                # بتشوف هل الملف ده اتسجل قبل كده بـ status = COMPLETED ولا لأ
                sql = text("SELECT COUNT(*) FROM SYS_FILES_LOG WHERE FILE_NAME = :f AND STATUS = 'COMPLETED'")
                return conn.execute(sql, {"f": filename}).scalar() > 0
        except:
            return False


    # ---------------------------------------------------------
    # الدالة الناقصة (حطها قبل def run مباشرة)
    # ---------------------------------------------------------
    def _read_file_head(self, file_path, nrows=2):
        ext = file_path.lower().split('.')[-1]
        try:
            if ext in ['xlsx', 'xls', 'xlsm']:
                try:
                    return pd.read_excel(file_path, nrows=nrows, header=None, dtype=str, engine='calamine')
                except Exception:
                    return pd.read_excel(file_path, nrows=nrows, header=None, dtype=str)
            for enc in ['utf-8-sig', 'utf-8', 'cp1256', 'latin1']:
                try:
                    return pd.read_csv(file_path, nrows=nrows, header=None, dtype=str, encoding=enc)
                except Exception:
                    continue
            return pd.DataFrame()
        except Exception:
            return pd.DataFrame()

        # ---------------------------------------------------------
    # دالة الأرشفة الناقصة (حطها قبل def run مباشرة)
    # ---------------------------------------------------------
    def archive_file(self, file_path, status_folder):
        try:
            # نحدد اسم الفولدر (مثلاً Processed)
            dest_dir = os.path.join(self.root_folder, status_folder)

            # لو الفولدر مش موجود نعمله
            if not os.path.exists(dest_dir):
                os.makedirs(dest_dir)

            # نحدد المسار الجديد للملف
            file_name = os.path.basename(file_path)
            dest_path = os.path.join(dest_dir, file_name)

            # لو الملف موجود هناك، نزود عليه التاريخ عشان ميمسحش القديم
            if os.path.exists(dest_path):
                name, ext = os.path.splitext(file_name)
                timestamp = int(time.time())
                dest_path = os.path.join(dest_dir, f"{name}_{timestamp}{ext}")

            # نقل الملف
            shutil.move(file_path, dest_path)

        except Exception as e:
            self._log(f"⚠️ Archive Warning: {e}", "WARNING")

    #

    #
    def run(self):

        all_files = self._collect_data_files()

        if not self._phase_1_global_scan(all_files):
            return {"files_total": len(all_files), "files_failed": 0, "files_done": 0,
                    "rows_inserted": 0, "rows_dropped": 0, "aborted": True}

        self.logger.log("=" * 60)

        self.logger.log("🚀 PHASE 2: Importing Data & Smart Name Splitting (V11 - Ultimate Security)...")

        self.staging_table = new_staging_table_name()
        self._log(f"🧱 Staging table for this run: {self.staging_table}")

        known_schema_cols = set(self.global_schema_map.keys())

        # =====================================================

        # 1. القائمة القياسية

        # =====================================================

        standard_ordered_cols = [

            "CBR", "CNO", "CCER", "CGL", "CSB", "CDATT", "CCLNT", "CTYP", "CNAME", "CAMT",

            "CDAT1", "CSEQ", "CCOD2", "CSNO1", "CDAT2", "CCOD3", "CCOD4", "CCOD5", "CDAT3",

            "CCOD6", "CCOD7", "CDAT4", "CDAT7", "CDAT8", "CCOD8", "CDAT5", "CDAT9", "CBRT",

            "CCLNTT", "CAMT1", "CAMT2", "CAMT3", "CDAT12", "CCOD10", "CDAT6", "CAMT4",

            "CAMT5", "CMCOD", "CCOD9", "CEE", "CDAT10", "CDAT11", "CFLR"

        ]

        # =====================================================

        # 4. اللوب الرئيسي

        # =====================================================

        total_files = len(all_files)

        try:
            for i, f_path in enumerate(all_files):

                if self.stop_event.is_set(): break

                fname = os.path.basename(f_path)

                self._log(f"[{i + 1}/{total_files}] 📂 {fname}")

                rows_inserted = 0

                try:

                    chunk_gen = self.read_file_chunks(f_path, chunk_size=100000)

                    is_header_detected = False

                    file_columns = []

                    current_sheet_key = None

                    for idx, df_chunk in enumerate(chunk_gen):

                        # شيت جديد = كشف ترويسة جديد (وإلا ترويسة الشيت التاني هتتستورد كصف بيانات)
                        if self._current_sheet_key != current_sheet_key:
                            current_sheet_key = self._current_sheet_key
                            is_header_detected = False
                            file_columns = []

                        if df_chunk.empty: continue

                        if not is_header_detected:

                            header_idx = -1

                            raw_rows = [df_chunk.iloc[r].tolist()
                                        for r in range(min(HEADER_SCAN_ROWS, len(df_chunk)))]

                            header_idx, row_vals = find_header_row(raw_rows, known_schema_cols)

                            if header_idx >= 0:
                                file_columns = row_vals

                                df_chunk = df_chunk.iloc[header_idx + 1:].copy()

                                is_header_detected = True

                            if not is_header_detected:

                                current_file_cols = df_chunk.shape[1]

                                fallback = list(standard_ordered_cols)

                                if current_file_cols > len(fallback):

                                    df_chunk = df_chunk.iloc[:, :len(fallback)]

                                    file_columns = fallback

                                elif current_file_cols < len(fallback):

                                    file_columns = fallback[:len(df_chunk.columns)]

                                else:

                                    file_columns = fallback

                                is_header_detected = True

                                garbage_pattern = r'^[dD],[fF]|[fF][dD][wW]|^\?+|Code|^0$|^0\.0'

                                mask_garbage = df_chunk.iloc[:, 0].astype(str).str.contains(garbage_pattern, case=False,

                                                                                            na=False)

                                df_chunk = df_chunk[~mask_garbage]

                                if df_chunk.empty: continue

                        # تنبيه لو الملف فيه عمود مش في خريطة الـschema (مش هيتستورد)
                        unknown_cols = [c for c in file_columns if c not in known_schema_cols and c != "UNK"]
                        warn_key = (fname, tuple(sorted(unknown_cols)))
                        if unknown_cols and warn_key not in self._warned_unknown_cols:
                            self._warned_unknown_cols.add(warn_key)
                            self._log(f"    ⚠️ Columns not in schema (ignored): {', '.join(unknown_cols[:10])}", "WARNING")

                        if len(df_chunk.columns) == len(file_columns):
                            df_chunk.columns = file_columns
                        else:
                            df_chunk.columns = [f"COL_{x}" for x in range(len(df_chunk.columns))]
                            continue
                        # الإصلاح على أعمدة النصوص اللي فيها عربي/ترميز قديم بس (مش الـ40 عمود)
                        fix_cols = columns_needing_name_fix(df_chunk)
                        if fix_cols:
                            df_chunk = df_chunk.copy()
                            for col in fix_cols:
                                df_chunk[col] = fix_name_column(df_chunk[col])
                        valid_cols = [c for c in df_chunk.columns if c in self.global_schema_map]
                        if not valid_cols:
                            self._warn_no_valid_columns(fname, df_chunk)
                            continue
                        df_final = df_chunk[valid_cols].copy()
                        for col in df_final.columns:
                            if (
                                    'date' in col.lower()
                                    or 'time' in col.lower()
                                    or col.upper().startswith('CDAT')
                            ):
                                try:
                                    df_final[col] = pd.to_datetime(df_final[col], errors='coerce',
                                                                   dayfirst=True).dt.strftime('%Y-%m-%d')
                                    df_final[col] = df_final[col].fillna('')
                                except:
                                    pass
                        for col in df_final.columns:
                            if 'date' in col.lower(): continue
                            try:
                                original_nans = df_final[col].isna().sum()
                                s_numeric = pd.to_numeric(df_final[col], errors='coerce')
                                if s_numeric.isna().sum() <= original_nans:
                                    if not s_numeric.isna().all(): df_final[col] = s_numeric.round(2)
                            except:
                                pass
                        # 🔥 الهاش على العمود كله مرة واحدة (نفس صيغة الهاش القديمة بالحرف)
                        df_final['SYS_HASH'] = compute_row_hashes(df_final).values
                        df_final['SYS_FOLDER'] = os.path.basename(os.path.dirname(f_path))
                        df_final['SYS_FILE'] = fname
                        df_final['SYS_CREATED'] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        df_final = df_final.loc[:, ~df_final.columns.duplicated()]
                        cols_list_str = ", ".join(quote_ident(c) for c in df_final.columns)
                        deploy = build_deploy_sql(self.table_name, cols_list_str, self.staging_table)
                        with self.db.engine.begin() as conn:
                            # staging خاص بالـrun بأنواع محددة: إنشاء مرة واحدة + TRUNCATE كل دفعة
                            self._prepare_staging(conn, df_final, self.staging_table)
                            df_final.to_sql(self.staging_table, conn, if_exists='append', index=False, chunksize=5000)
                            # مسحة واحدة على الـstaging -> جدول مؤقت -> عد + نشر + فهرس
                            # (كل جملة في استدعاء منفصل، وكلهم على نفس الاتصال)
                            batch_added = execute_deploy(conn, deploy)
                            rows_inserted += batch_added
                            self.rows_inserted_total += batch_added
                        self._log(f"    ➕ Batch processed. New unique records: {batch_added}")
                        gc.collect()
                    self._log(f"✅ Finished {fname}: {rows_inserted} new rows.")
                except Exception as e:
                    self._mark_file_failed(fname, e)
                    gc.collect()
        finally:
            self._drop_staging_table()

        if self.rows_dropped:
            self._log(f"⚠️ Total rows skipped (no schema match): {self.rows_dropped}", "WARNING")

        if self.failed_files:
            self._log(f"❌ Import finished with {self.failed_files} failed file(s) out of {total_files}. "
                      f"Rows inserted: {self.rows_inserted_total}.", "ERROR")
        else:
            self._log(f"✅ Import finished: {total_files} file(s), {self.rows_inserted_total} new rows.")

        self.logger.log("\n🏁 JOB DONE.")

        return {
            "files_total": total_files,
            "files_failed": self.failed_files,
            "files_done": total_files - self.failed_files,
            "rows_inserted": self.rows_inserted_total,
            "rows_dropped": self.rows_dropped,
            "aborted": False,
        }