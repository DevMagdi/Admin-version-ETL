import os
import getpass
import sys
import datetime
import re
import hashlib

import os
import getpass
import re

# =========================================================
# 📦 مسارات ملفات البيانات (الشعار والخط)
# =========================================================
# الملفات دي بتتقرا وقت التشغيل، ومكانها مختلف في كل وضع تشغيل:
#   - التطوير: مجلد الملفات المصدرية.
#   - Nuitka --standalone: جنب الـ exe جوه main.dist.
#   - Nuitka --onefile: جوه مجلد مؤقت بتفك فيه Nuitka الـ exe، مش جنب الـ exe.
# الدالة اللي تحت هي المكان الوحيد اللي بيعرف الفرق ده.
DATA_FILES = (
    "logo.ico",
    "logo.png",
    "logo.jpeg",
    "logo.jpg",
    "Amiri-Regular.ttf",
)


def is_compiled():
    """هل بنشتغل من جوه ملف مبني بـ Nuitka (standalone أو onefile)؟"""
    return "__compiled__" in globals() or bool(getattr(sys, "frozen", False))


def get_app_dir():
    """
    مجلد البرنامج نفسه (اللي فيه الـ exe).

    - onefile: ``sys.argv[0]`` بيشاور على الملف المؤقت اللي اتفك، والمسار
      الأصلي اللي المستخدم داس عليه بيبقى في ``__compiled__.original_argv0``.
    - standalone: الـ exe جنبه ملفات البيانات، فمجلد ``sys.argv[0]`` صح.
    - التطوير: مجلد الملفات المصدرية.
    """
    compiled = globals().get("__compiled__")
    original = getattr(compiled, "original_argv0", None) if compiled is not None else None
    if original:
        return os.path.dirname(os.path.abspath(original))
    if is_compiled():
        return os.path.dirname(os.path.abspath(sys.argv[0]))
    return os.path.dirname(os.path.abspath(__file__))


def _resource_dirs():
    """
    الأماكن اللي ممكن ملفات البيانات تكون فيها، بالترتيب.

    في onefile الملفات بتتفك في ``__compiled__.containing_dir`` وده مش مجلد
    الـ exe، فبنجرّب المكانين وبناخد أول مكان فيه الملف فعلاً — من غير ما
    نعتمد على مسار واحد بعينه.
    """
    dirs = []

    def add(path):
        if not path:
            return
        path = os.path.abspath(path)
        if path not in dirs:
            dirs.append(path)

    compiled = globals().get("__compiled__")
    if compiled is not None:
        add(getattr(compiled, "containing_dir", None))
    add(get_app_dir())
    try:
        add(os.path.dirname(os.path.abspath(__file__)))
    except NameError:
        pass
    add(os.getcwd())
    return dirs


def resource_path(filename):
    """
    مسار ملف بيانات (شعار/خط) — أول مسار موجود فعلاً.

    لو الملف مش موجود في أي مكان بنرجع أول مسار متوقع، عشان رسالة الخطأ
    تبقى مفهومة بدل ما الكود يقع وهو بيدوّر على الملف.
    """
    dirs = _resource_dirs()
    for directory in dirs:
        candidate = os.path.join(directory, filename)
        if os.path.isfile(candidate):
            return candidate
    return os.path.join(dirs[0], filename)


def find_resource(*filenames):
    """أول ملف موجود من الأسماء دي، أو None لو مفيش ولا واحد."""
    for filename in filenames:
        path = resource_path(filename)
        if os.path.isfile(path):
            return path
    return None


def get_user_data_dir():
    """إرجاع مجلد خاص بالمستخدم الحالي لحفظ الإعدادات واللوجات (Citrix Ready)"""
    app_data_dir = os.environ.get('LOCALAPPDATA', os.path.expanduser('~'))
    fgs_dir = os.path.join(app_data_dir, "FGS_Smart_ETL")
    os.makedirs(fgs_dir, exist_ok=True)
    return fgs_dir

def get_config_path(filename="config.json"):
    """جلب مسار ملف الإعدادات الخاص بالمستخدم"""
    return os.path.join(get_user_data_dir(), filename)

# ... (وبعدين دالة get_log_path اللي عملناها قبل كده بتستخدم نفس get_user_data_dir)
def get_log_path():
    try:
        username = getpass.getuser()
    except:
        username = os.environ.get('USERNAME', 'Unknown_User')

    username = re.sub(r'[\\/*?:"<>|]', "_", username)
    return os.path.join(get_user_data_dir(), f"FIB_ETL_logs_{username}.log")
def get_log_path():
    """مسار ذكي لسيتركس: يحفظ اللوج في فولدر خاص بكل مستخدم"""
    try:
        username = getpass.getuser()
    except:
        username = os.environ.get('USERNAME', 'Unknown_User')

    # 🔥 الحل السحري: تنظيف اسم المستخدم من أي علامات زي \ بتاعت الدومين
    username = re.sub(r'[\\/*?:"<>|]', "_", username)

    # استخدام LOCALAPPDATA الخاص بالمستخدم في الويندوز/سيتركس
    app_data_dir = os.environ.get('LOCALAPPDATA', os.path.expanduser('~'))
    fgs_dir = os.path.join(app_data_dir, "FGS_Smart_ETL")

    # إنشاء المجلد لو مش موجود
    os.makedirs(fgs_dir, exist_ok=True)

    # اسم الملف يحتوي على اسم المستخدم النظيف
    return os.path.join(fgs_dir, f"FIB_ETL_logs_{username}.log")


# باقي كود EnterpriseLogger كما هو بدون تعديل...

class EnterpriseLogger:
    def __init__(self, callback=None):
        self.callback = callback
        self.log_file = get_log_path()

        # 🔥 جلب اسم المستخدم الفعلي اللي فاتح الـ Session على Citrix
        try:
            self.current_user = getpass.getuser()
        except:
            self.current_user = os.environ.get('USERNAME', 'Unknown_User')

    def log(self, message, type="INFO", indent=0):
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        prefix = " " * (indent * 4)

        # 🔥 إضافة اسم المستخدم [User: Magdi] مثلاً في كل سطر لوج أوتوماتيكياً
        full_msg = f"[{timestamp}] [{type}] [User: {self.current_user}] {prefix}{message}"

        # 1. طباعة في الكونسول (للمبرمج)
        print(full_msg)

        # 2. إرسال للواجهة (للمستخدم)
        if self.callback:
            try:
                self.callback(full_msg + "\n", type)
            except:
                pass

        # 3. 📝 تسجيل في الملف بجانب الـ EXE
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(full_msg + "\n")
        except:
            pass


class DataProcessor:
    @staticmethod
    def clean_column_name(col_name):
        if not col_name: return "EMPTY_COL"
        col_name = str(col_name).strip().upper()
        # تنظيف الاسم والسماح بالحروف والأرقام فقط
        clean = re.sub(r'[^\w\u0600-\u06FF]+', '_', col_name)
        return clean.strip('_')

    @staticmethod
    def generate_row_hash(df):
        """
        🚀 Ultra-Fast Vectorized Hashing
        """
        # تحويل الداتا كلها لنصوص وتعبئة الفراغات
        # استخدام fillna مهم جداً عشان الـ Null ميبوظش الهاش
        df_str = df.astype(str).fillna("##NULL##")

        # دمج الأعمدة كلها في نص واحد طويل لكل صف
        # Axis=1 يعني ادمج بالعرض (الصف)
        combined = df_str.apply(lambda x: '|'.join(x), axis=1)

        # حساب MD5
        return combined.apply(lambda x: hashlib.md5(x.encode('utf-8')).hexdigest())
