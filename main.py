import sys
import os
import json
from tkinter import messagebox
import warnings
import traceback
import datetime
import tkinter as tk
import getpass


# =========================================================
# 🛠️ تحديد مسار إعدادات المستخدم (Citrix Ready)
# =========================================================
def get_user_data_dir():
    """إرجاع مجلد خاص بالمستخدم الحالي لحفظ الإعدادات واللوج بعيداً عن مجلد البرنامج"""
    app_data_dir = os.environ.get('LOCALAPPDATA', os.path.expanduser('~'))
    fgs_dir = os.path.join(app_data_dir, "FGS_Smart_ETL")
    os.makedirs(fgs_dir, exist_ok=True)
    return fgs_dir


def get_config_path(filename="config.json"):
    """كل مستخدم هيكون ليه ملف config.json خاص بيه في السيتركس"""
    return os.path.join(get_user_data_dir(), filename)


# (يفضل استخدام دي للملفات الثابتة فقط زي الصور)
def get_real_path():
    if getattr(sys, 'frozen', False) or '__compiled__' in globals():
        return os.path.dirname(os.path.abspath(sys.argv[0]))
    else:
        return os.path.dirname(os.path.abspath(__file__))


REAL_PATH = get_real_path()
os.chdir(REAL_PATH)


# =========================================================

def global_exception_handler(exctype, value, tb):
    """التقاط الانهيارات وتسجيلها في مسار المستخدم"""
    try:
        username = getpass.getuser()
    except:
        username = os.environ.get('USERNAME', 'Unknown_User')

    # 🔥 تنظيف اسم المستخدم هنا كمان
    import re
    username = re.sub(r'[\\/*?:"<>|]', "_", username)

    log_path = os.path.join(get_user_data_dir(), f"FIB_ETL_logs_{username}.log")
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    error_msg = "".join(traceback.format_exception(exctype, value, tb))
    error_root = tk.Tk()
    error_root.withdraw()

    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n[{timestamp}] [CRITICAL ERROR] App Crashed:\n")
            f.write(error_msg + "\n")
            f.write("=" * 50 + "\n")
        error_root.iconbitmap(os.path.join(REAL_PATH, "logo.ico"))
    except Exception as e:
        print(f"Failed to write crash log: {e}") # لطباعة الخطأ لو فشل

    messagebox.showerror("Fatal Error", f"حدث خطأ غير متوقع وتم إغلاق البرنامج.\nتم حفظ الخطأ في:\n{log_path}",
                         parent=error_root)
    error_root.destroy()


sys.excepthook = global_exception_handler
# استدعاء الواجهة
try:
    from gui import FGSApp
except ImportError as e:
    messagebox.showerror("Critical Error", f"Failed to load GUI Module:\n{e}")
    sys.exit(1)

# استدعاء نظام الحماية
try:
    from license_guard import LicenseGuard
except ImportError:
    LicenseGuard = None

warnings.filterwarnings("ignore")

if __name__ == "__main__":

    # 1. تجهيز بيانات الرخصة الافتراضية (غير مفعل)
    license_data_package = {
        "active": False,
        "mid": "LOADING...",
        "expiry": "DEMO MODE",
        "key_str": ""
    }

    # 2. محاولة جلب رقم الجهاز
    if LicenseGuard:
        try:
            real_machine_id = LicenseGuard.get_machine_fingerprint()
            license_data_package["mid"] = real_machine_id
        except Exception as e:
            license_data_package["mid"] = "ID-ERROR"
            print(f"ID Error: {e}")

        # 🔥 التعديل هنا: قراءة الـ config من مسار المستخدم الخاص بـ Citrix
        config_path = get_config_path("config.json")
        saved_key = ""

        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # نجيب الكود لو موجود
                    if "license_info" in data and "key" in data["license_info"]:
                        saved_key = data["license_info"]["key"]
            except Exception as e:
                print(f"Config Load Error: {e}")

        # 4. لو لقينا كود محفوظ، نفحصه فوراً
        if saved_key:
            license_data_package["key_str"] = saved_key
            is_valid, msg = LicenseGuard.validate_license_string(saved_key)

            if is_valid:
                # استخراج تاريخ الانتهاء من الرسالة
                expiry_date = msg.replace("✅ Licensed until:", "").strip()
                license_data_package["active"] = True
                license_data_package["expiry"] = expiry_date
            else:
                # لو الكود المحفوظ قديم أو غير صالح
                license_data_package["active"] = False
                license_data_package["expiry"] = "EXPIRED / INVALID"

    # 5. تشغيل التطبيق (سواء مفعل أو لا)
    try:
        app = FGSApp(license_data=license_data_package)
        app.mainloop()
    except Exception as e:
        messagebox.showerror("Crash", f"Application Crashed:\n{e}")


sys.excepthook = global_exception_handler
# استدعاء الواجهة
try:
    from gui import FGSApp
except ImportError as e:
    messagebox.showerror("Critical Error", f"Failed to load GUI Module:\n{e}")
    sys.exit(1)

# استدعاء نظام الحماية
try:
    from license_guard import LicenseGuard
except ImportError:
    LicenseGuard = None

warnings.filterwarnings("ignore")

if __name__ == "__main__":

    # 1. تجهيز بيانات الرخصة الافتراضية (غير مفعل)
    license_data_package = {
        "active": False,
        "mid": "LOADING...",
        "expiry": "DEMO MODE",
        "key_str": ""
    }

    # 2. محاولة جلب رقم الجهاز
    if LicenseGuard:
        try:
            real_machine_id = LicenseGuard.get_machine_fingerprint()
            license_data_package["mid"] = real_machine_id
        except Exception as e:
            license_data_package["mid"] = "ID-ERROR"
            print(f"ID Error: {e}")

        # 3. محاولة قراءة كود التفعيل المحفوظ من config.json (بدلاً من license.key)
        config_path = os.path.join(REAL_PATH, "config.json")
        saved_key = ""

        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # نجيب الكود لو موجود
                    if "license_info" in data and "key" in data["license_info"]:
                        saved_key = data["license_info"]["key"]
            except:
                pass  # لو فيه مشكلة في القراءة مش مهم، البرنامج يفتح

        # 4. لو لقينا كود محفوظ، نفحصه فوراً
        if saved_key:
            license_data_package["key_str"] = saved_key
            is_valid, msg = LicenseGuard.validate_license_string(saved_key)

            if is_valid:
                # استخراج تاريخ الانتهاء من الرسالة
                expiry_date = msg.replace("✅ Licensed until:", "").strip()
                license_data_package["active"] = True
                license_data_package["expiry"] = expiry_date
            else:
                # لو الكود المحفوظ قديم أو غير صالح
                license_data_package["active"] = False
                license_data_package["expiry"] = "EXPIRED / INVALID"

    # 5. تشغيل التطبيق (سواء مفعل أو لا)
    try:
        app = FGSApp(license_data=license_data_package)
        app.mainloop()
    except Exception as e:
        messagebox.showerror("Crash", f"Application Crashed:\n{e}")