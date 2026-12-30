# -*- coding: utf-8 -*-
"""
build/build.py — يبني exe نسخة الأدمن (Admin-version-ETL) بـ Nuitka.

الأمر اللي بيتبني بيه البرنامج، وكل راية هنا في مكانها:

    python -m nuitka
        --standalone
        --report=build/build-report.xml
        --windows-console-mode=disable
        --windows-icon-from-ico=logo.ico
        --enable-plugin=tk-inter
        --include-package=customtkinter
        --include-package-data=customtkinter
        --include-module=gui
        --include-module=etl
        --include-module=database
        --include-module=config
        --include-module=utils
        --include-module=access_migrator
        --include-module=license_guard
        --include-package=pyodbc
        --include-package=sqlalchemy
        --include-package=openpyxl
        --include-package=xlrd
        --include-package=python_calamine
        --include-package=reportlab
        --include-package=tksheet
        --include-package=xlsxwriter
        --include-data-files=Amiri-Regular.ttf=Amiri-Regular.ttf
        --include-data-files=logo.ico=logo.ico
        --include-data-files=logo.png=logo.png
        --include-data-files=logo.jpeg=logo.jpeg
        --include-data-files=logo.jpg=logo.jpg
        main.py

الفروق عن نسخة PythonProject (اللي المشروع ده متفرّع منها):

- الواجهة هنا ملف واحد ``gui.py`` مش حزمة، فبدل ``--include-package=gui``
  بنحط ``--include-module`` لكل موديولات المشروع. ``gui.py`` بينادي ``etl``
  و``access_migrator`` بـ ``import`` جوه دالة وقت الضغط على زرار، والتصريح
  بيهم هنا بيخلّي البناء مش معتمد على تحليل Nuitka للاستيرادات الجوّه
  الدوال (اللي بيتأثر بأي ``try/except`` حوالين الاستيراد).
- مفيش ``license_public_key.py`` ولا ``tools/license.py`` في المشروع ده؛
  الترخيص في ``license_guard.py`` بمفتاح جوه الملف نفسه، فمفيش فحص مفتاح
  عام قبل البناء.
- مفيش ``version.py``؛ الإصدار بيتقرا من ``VERSION`` في ``config.py``
  (وقيمته الافتراضية 3.5.0 لأن ``.env`` مش بيتشحن جوه الـ exe).
- ملفات البيانات هنا خمسة: الخط ``Amiri-Regular.ttf`` والأيقونة ``logo.ico``
  والشعار ``logo.png`` و``logo.jpeg`` و``logo.jpg`` (الكود بيجرّبهم بالترتيب
  في أكتر من شاشة).

اللي **مش** بيدخل جوه الـ exe بالتصميم:

- ``config.json`` — إعدادات وقيم حساسة، والبرنامج بيقراها من
  ``%LOCALAPPDATA%\\FGS_Smart_ETL\\``.
- ``.env`` — نفس السبب، و``config.py`` بيقراه من مجلد التشغيل.
- ``sys_grace.dat`` — ملف حالة الترخيص بتاع الجهاز، بيتكتب وقت التشغيل.

البناء بيفحص بعد ما يخلص إن التلاتة دول مش موجودين في المخرجات، وبيقف لو
لقى أي واحد فيهم.

التشغيل (من جذر المستودع):
    build\\build.cmd                      (دبل كليك على ويندوز — نسخة مجلد main.dist)
    python build\\build.py                (نسخة مجلد: exe + ملفات البيانات جنبه)
    python build\\build.py --onefile      (نسخة ملف واحد main.exe يشتغل من أي فولدر)
    python build\\build.py --dry-run      (يطبع الأمر ويتأكد من المتطلبات من غير بناء)

الوضعين:

- الافتراضي ``--standalone``: بيطلع مجلد ``main.dist`` فيه الـ exe وملفات
  البيانات جنبه (الشعار والخط وثيمات customtkinter). لو حد نقل ``main.exe``
  لوحده برّه المجلد، البرنامج بيفتح ويقع على أول ثيم ناقص (blue.json).
- ``--onefile``: بيطلع ملف ``main.exe`` واحد فيه كل حاجة، بيتفك في مجلد مؤقت
  وقت التشغيل، فبيشتغل من أي فولدر من غير أي ملفات جنبه.
"""
import argparse
import ast
import importlib.metadata
import importlib.util
import os
import pathlib
import subprocess
import sys
import xml.etree.ElementTree as ET

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]

ENTRY_SCRIPT = "main.py"
# Nuitka --standalone بيعمل مجلد <اسم السكربت>.dist جنب مكان التشغيل
OUTPUT_DIR_NAME = pathlib.Path(ENTRY_SCRIPT).stem + ".dist"
# مجلد البناء اللي Nuitka بتكمّل فيه كل موديول (module.<name>.c/.o).
BUILD_DIR_NAME = pathlib.Path(ENTRY_SCRIPT).stem + ".build"
# تقرير Nuitka جوه مجلد build نفسه عشان ميفضلش ملف زيادة في جذر المستودع
REPORT_FILE = "build/build-report.xml"

# وضع الملف الواحد: الناتج ملف واحد في جذر المستودع بدل مجلد main.dist
ONEFILE_EXE_NAME = pathlib.Path(ENTRY_SCRIPT).stem + (".exe" if os.name == "nt" else ".bin")

# ثيمات customtkinter اللي البرنامج بيقراها وقت الفتح. لو مش مع الـ exe
# بيفتح ويقع بـ FileNotFoundError على blue.json.
CUSTOMTKINTER_THEMES = ("blue.json", "dark-blue.json", "green.json")

# ملفات بتتحط جنب الـ exe وبيقراها البرنامج وقت التشغيل. لازم تكون موجودة
# في جذر المستودع وقت البناء، ولازم تتلاقى في المخرجات بعد البناء.
DATA_FILES = (
    "Amiri-Regular.ttf",  # خط تصدير PDF والشاشات
    "logo.ico",           # أيقونة الـ exe والنافذة
    "logo.png",           # الشعار الأساسي
    "logo.jpeg",          # بديل بيجرّبه الكود
    "logo.jpg",           # بديل تاني بيجرّبه الكود
)

# موديولات المشروع. مش كلها مستوردة استيراد ثابت من ``main.py`` (مثلاً
# ``etl`` و``access_migrator`` بيتستوردوا جوه دالة في ``gui.py``)، فبنصرّح
# بيهم كلهم بدل ما نسيب Nuitka تخمّن.
PROJECT_MODULES = (
    "gui",
    "etl",
    "database",
    "config",
    "utils",
    "access_migrator",
    "license_guard",
)

# ملفات ممنوع تدخل الـ exe: إعدادات وأسرار وحالة ترخيص محلية.
FORBIDDEN_IN_BUILD = ("config.json", ".env", "sys_grace.dat")

# حزم بتتحمّل بالاسم وقت التشغيل (مش استيراد ثابت)، فNuitka لازم تتحط صريح.
# دي كمان اللي بيتأكد إنها متثبتة في نسخة بايثون اللي بتبني — لأن Nuitka
# بتتخطى أي --include-package مش موجودة بهدوء، والنتيجة نسخة ناقصة.
INCLUDE_PACKAGES = (
    "pyodbc",          # SQLAlchemy بتستوردها بالاسم عند أول اتصال
    "sqlalchemy",      # اللهجات (dialects) بتتحمّل بالاسم
    "openpyxl",        # pandas بتستوردها في read_excel/to_excel
    "xlrd",            # محرّك .xls في etl.py
    "python_calamine", # محرّك إكسل السريع اللي etl.py بيستخدمه أول حاجة
    "reportlab",       # تصدير PDF، مطلوب عشان التصدير يشتغل
    "tksheet",         # شاشة النويعري
    "xlsxwriter",      # تصدير ملفات Excel
)

# متطلبات إلزامية زيادة على اللي فوق: حزم مستوردة استيراد ثابت في
# ``main.py`` / ``gui.py`` / ``etl.py`` / ``config.py``. لو واحدة مش متثبتة
# في النسخة اللي بتبني، الـ exe بيطلع شغال لحد أول استخدام ليها.
# (اسم الموديول هنا، واسم التثبيت في pip تحت في PIP_NAMES)
REQUIRED_MODULES = INCLUDE_PACKAGES + (
    "customtkinter",
    "pandas",
    "numpy",
    "PIL",
    "dotenv",
)

# حزم اختيارية بتتضم لو متثبتة، وبيطلع تحذير لو مش متثبتة بدل ما البناء يقف:
# ``arabic_reshaper`` و``bidi`` لتحسين تشكيل وعرض العربي في ملفات PDF.
OPTIONAL_INCLUDES = (
    "arabic_reshaper",
    "bidi",
)

# أسماء التثبيت بـpip — عشان رسالة الخطأ تقول الأمر الصح مش اسم الموديول.
PIP_NAMES = {
    "pyodbc": "pyodbc",
    "sqlalchemy": "SQLAlchemy",
    "openpyxl": "openpyxl",
    "xlrd": "xlrd",
    "python_calamine": "python-calamine",
    "customtkinter": "customtkinter",
    "pandas": "pandas",
    "numpy": "numpy",
    "PIL": "Pillow",
    "dotenv": "python-dotenv",
    "reportlab": "reportlab",
    "arabic_reshaper": "arabic-reshaper",
    "bidi": "python-bidi",
    "tksheet": "tksheet",
    "xlsxwriter": "XlsxWriter",
}

# الملفات/المجلدات اللي لازم تبقى موجودة في main.dist بعد البناء.
# دي الحزم اللي بتتحمّل بالاسم وقت التشغيل؛ لو واحدة ناقصة البرنامج بيفتح
# ويقع عند أول استخدام ليها.
#
# القاعدة: مفيش اسم هنا إلا وله `--include-package` في INCLUDE_PACKAGES.
# السبب إن دي القايمة الوحيدة اللي الفحص المسبق بيضمن وجودها في نسخة بايثون
# اللي بتبني. أي حزمة برّه القايمة دي (زي dotenv اللي config.py بيستوردها)
# ممكن تكون مش متثبتة عند اللي بيبني، فNuitka بتسيبها بره الـ exe من غير ما
# تقول — ولو طلبناها هنا البناء هيفشل على جهاز سليم والبرنامج شغال عادي من
# غيرها.
REQUIRED_IN_BUILD = {
    "pyodbc": "pyodbc",
    "sqlalchemy": "sqlalchemy",
    "openpyxl": "openpyxl",
}


class BuildError(Exception):
    """فشل قبل البناء أو فيه — الرسالة بتوصل للمستخدم زي ما هي."""


def utf8_console():
    """
    يخلّي طباعة العربي تنجح في كونسول ويندوز مهما كانت صفحة الترميز.

    من غير كده أول رسالة عربي في cmd.exe بتقع بـUnicodeEncodeError، والرسالة
    اللي المفروض تقول سبب الفشل هي نفسها اللي بتضيع.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except Exception:
            pass


def _string_from_expr(node):
    """نص ثابت من تعبير: ``"3.5.0"`` أو ``os.getenv("APP_VERSION", "3.5.0")``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value.strip() or None
    if isinstance(node, ast.Call) and len(node.args) >= 2:
        default = node.args[1]
        if isinstance(default, ast.Constant) and isinstance(default.value, str):
            return default.value.strip() or None
    return None


def version_from_config(root=REPO_ROOT):
    """``SystemConfig.VERSION`` من ``config.py`` — القيمة الافتراضية بتاعة الكود."""
    path = pathlib.Path(root) / "config.py"
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return None
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != "SystemConfig":
            continue
        for item in node.body:
            if not isinstance(item, ast.Assign):
                continue
            if any(getattr(target, "id", None) == "VERSION" for target in item.targets):
                return _string_from_expr(item.value)
    return None


def read_version(root=REPO_ROOT):
    """
    (الإصدار, مصدره) — من ``version.py`` لو موجود، وإلا من ``config.py``.

    المشروع ده مالوش ``version.py``، و``config.py`` بياخد ``APP_VERSION`` من
    ``.env``، و``.env`` مش بيتشحن جوه الـ exe — يعني القيمة اللي هتشتغل فعلاً
    هي الافتراضية اللي في ``config.py``، وهي دي اللي بنطبعها.
    """
    version_file = pathlib.Path(root) / "version.py"
    if version_file.is_file():
        try:
            tree = ast.parse(version_file.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            tree = None
        for node in (tree.body if tree else ()):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__version__":
                    text = _string_from_expr(node.value)
                    if text:
                        return text, "version.py"
    from_config = version_from_config(root)
    if from_config:
        return from_config, "config.py (VERSION)"
    return None, ""


def missing_inputs(root=REPO_ROOT):
    """ملفات البيانات اللي البناء بيحطها جنب الـ exe والناقصة من جذر المستودع."""
    root = pathlib.Path(root)
    return [name for name in DATA_FILES if not (root / name).is_file()]


def missing_modules(modules):
    """
    الحزم اللي مش متثبتة في نسخة بايثون اللي بتبني.

    Nuitka بتتخطى `--include-package` لحزمة مش موجودة **بهدوء** وتكمّل البناء
    بنجاح، فالنسخة تطلع ناقصة من غير ما حد ياخد باله. الفحص ده بيوقف البناء
    قبل ما يبدأ ويقول اسم الحزمة وأمر التثبيت.
    """
    missing = []
    for module in modules:
        try:
            spec = importlib.util.find_spec(module)
        except Exception:
            spec = None
        if spec is None:
            missing.append(module)
    return missing


def install_hint(modules):
    """أمر pip اللي يثبت الحزم الناقصة بالأسماء اللي على PyPI."""
    names = " ".join(PIP_NAMES.get(module, module) for module in modules)
    return f"{sys.executable} -m pip install {names}"


def optional_includes():
    """(اللي هيتضم, اللي ناقص) من الحزم الاختيارية."""
    present, absent = [], []
    for module in OPTIONAL_INCLUDES:
        try:
            found = importlib.util.find_spec(module) is not None
        except Exception:
            found = False
        (present if found else absent).append(module)
    return present, absent


def nuitka_argv(root=REPO_ROOT, onefile=False):
    """
    رايات Nuitka للمشروع ده. الترتيب متسيب مقصوداً: أي تغيير هنا تغيير في
    شكل البناء.

    ``onefile=True`` بيبدّل ``--standalone`` بـ ``--onefile``: الناتج ملف واحد
    بدل مجلد، وده اللي بيخلّي الـ exe يشتغل لوحده من أي فولدر.
    """
    present, _absent = optional_includes()
    return [
        # نسخة مستقلة فيها بايثون والمكتبات — السيرفر مش محتاج بايثون متثبت.
        # في وضع الملف الواحد ده ملف واحد بيتفك في مجلد مؤقت وقت التشغيل.
        "--onefile" if onefile else "--standalone",
        # تقرير كامل بالموديولات اللي اتضمت — الفحص بعد البناء بيقراه
        f"--report={REPORT_FILE}",
        # برنامج واجهة: مفيش كونسول أسود بيظهر ورا الشاشة
        "--windows-console-mode=disable",
        # أيقونة الـ exe نفسها
        "--windows-icon-from-ico=logo.ico",
        # بلجن tkinter — من غيره Nuitka مش بتلقط Tk
        "--enable-plugin=tk-inter",
        # customtkinter بتحمّل الثيمات والخطوط من ملفات جوه الحزمة وقت التشغيل
        "--include-package=customtkinter",
        "--include-package-data=customtkinter",
        # ===== موديولات المشروع (الواجهة ملف واحد، مش حزمة) =====
        *[f"--include-module={module}" for module in PROJECT_MODULES],
        # ===== حزم بتتحمّل بالاسم وقت التشغيل (القايمة فوق) =====
        *[f"--include-package={package}" for package in INCLUDE_PACKAGES],
        # ===== حزم اختيارية: بتتضم لو متثبتة (تصدير PDF) =====
        *[f"--include-package={package}" for package in present],
        # ملفات البيانات اللي البرنامج بيقراها من جنب الـ exe
        *[f"--include-data-files={name}={name}" for name in DATA_FILES],
        # ملف التشغيل — آخر راية دايماً
        ENTRY_SCRIPT,
    ]


def packages_in_report(report_path):
    """
    أسماء الحزم العليا اللي Nuitka ضمّها فعلاً، من تقرير البناء.

    ده المرجع الصح: Nuitka بتخزّن موديولات البايثون الصافية **جوه الـ exe**،
    فمش بتبان كملفات في main.dist خالص — والبحث في المجلد كان بيقول «ناقصة»
    وهي موجودة. ``None`` معناها إن التقرير مش موجود أو مش مقروء.
    """
    try:
        tree = ET.parse(pathlib.Path(report_path))
    except (OSError, ET.ParseError):
        return None
    packages = set()
    for module in tree.getroot().iter("module"):
        name = module.get("name") or ""
        if name:
            packages.add(name.split(".")[0])
    return packages


def build_module_packages(build_dir):
    """
    الحزم اللي Nuitka كمّلت موديولاتها في مجلد البناء (module.<name>.c/.o).

    ده اللي بيثبت إن الحزمة اتجمّعت جوه الـ exe. ``None`` معناها إن المجلد
    مش موجود.
    """
    try:
        entries = list(pathlib.Path(build_dir).iterdir())
    except OSError:
        return None
    packages = set()
    for item in entries:
        name = item.name
        if not name.startswith("module."):
            continue
        stem = name[len("module."):]
        if "." not in stem:
            continue
        stem = stem.rsplit(".", 1)[0] if stem.rsplit(".", 1)[1] in ("c", "o", "const") else stem
        packages.add(stem.split(".")[0])
    return packages or None


def data_files_in_report(report_path):
    """
    مسارات ملفات البيانات اللي Nuitka سجّلت إنها اتضمّت (من تقرير البناء).

    ``None`` معناها إن التقرير مش موجود أو مش مقروء. ده الدليل الأساسي في
    وضع ``--onefile``: مفيش مجلد جنب الـ exe نفحصه، والتقرير هو اللي بيثبت
    إن الملفات دخلت جوه الـ exe.
    """
    try:
        tree = ET.parse(pathlib.Path(report_path))
    except (OSError, ET.ParseError):
        return None
    found = set()
    for tag in ("data_file", "data_blob", "data_file_generated"):
        for node in tree.getroot().iter(tag):
            name = node.get("name") or ""
            if name:
                found.add(name.replace("\\", "/"))
    return found


def theme_files_in_dir(dist_dir):
    """
    ملفات الثيمات الموجودة فعلاً في مجلد المخرجات.

    في وضع الملف الواحد Nuitka بتسيّب ``main.dist`` للفحص، فبنستفيد بيه
    كدليل تاني. ``None`` معناها إن المجلد مش موجود.
    """
    dist_dir = pathlib.Path(dist_dir)
    if not dist_dir.is_dir():
        return None
    found = []
    for path in dist_dir.rglob("*.json"):
        parts = path.parts
        if "themes" in parts and "customtkinter" in parts:
            found.append(str(path.relative_to(dist_dir)).replace("\\", "/"))
    return sorted(found)


def verify_customtkinter_themes(report_path, dist_dir=None):
    """
    يتأكد إن ثيمات customtkinter (ملفات JSON) دخلت النسخة فعلاً.

    من غير الثيمات البرنامج بيفتح ويقع بـ FileNotFoundError على blue.json —
    وده بالظبط اللي حصل لما الـ exe اتنقل برّه مجلد البناء. في وضع الملف
    الواحد مفيش مجلد جنب الـ exe، فالدليل هو تقرير Nuitka (ومجلد main.dist
    لو لسه موجود). لو مفيش أي دليل خالص بنقول كده بصراحة بدل ما نعدّي البناء
    وكأنه سليم.
    """
    report_files = data_files_in_report(report_path)
    from_report = sorted(
        path for path in (report_files or [])
        if "themes/" in path and path.endswith(".json")
    )
    from_dist = theme_files_in_dir(dist_dir) if dist_dir else None

    evidence = from_report + list(from_dist or [])
    missing = [
        name for name in CUSTOMTKINTER_THEMES
        if not any(path == name or path.endswith("/" + name) for path in evidence)
    ]
    if not missing:
        return []
    # «مفيش دليل خالص» غير «شوفنا ومفيش ثيمات»: الأول معناه إن الفحص نفسه
    # مجابش نتيجة (تقرير مش مقروء ولا مجلد مخرجات)، والتاني فشل حقيقي.
    looked_at_something = bool(report_files) or from_dist is not None
    if not looked_at_something:
        return [
            "مش قادر أتأكد إن ثيمات customtkinter دخلت الـ exe: مفيش تقرير "
            f"({pathlib.Path(report_path).name}) ومفيش مجلد مخرجات. "
            "البرنامج محتاج الثيمات دي وقت الفتح."
        ]
    return [
        "ثيمات customtkinter دي مش موجودة في النسخة: " + ", ".join(missing) +
        "\n  من غيرها البرنامج بيفتح ويقع على أول ثيم (blue.json)."
    ]


def forbidden_in_report(report_path):
    """ملفات الإعدادات والأسرار اللي اتضمّت جوه الـ exe حسب تقرير البناء."""
    files = data_files_in_report(report_path)
    if not files:
        return []
    found = []
    for name in FORBIDDEN_IN_BUILD:
        for path in files:
            if path == name or path.endswith("/" + name):
                found.append(name)
                break
    return found


def onefile_exe_path(root=REPO_ROOT):
    """مسار ملف الـ exe في وضع الملف الواحد."""
    return pathlib.Path(root) / ONEFILE_EXE_NAME


def verify_onefile_exe(exe_path):
    """
    فحص أساسي للملف الواحد: موجود، ملف فعلاً، وحجمه منطقي.

    الحجم مش رقم سحري دقيق: نسخة فيها بايثون وTk وpandas بتطلع عشرات
    الميجابايت، فملف أصغر من ميجا واحد معناه إن البناء مطلع حاجة ناقصة.
    """
    exe_path = pathlib.Path(exe_path)
    if not exe_path.is_file():
        return [f"ملف الـ exe مش موجود: {exe_path} — راجع لوج Nuitka فوق."]
    size = exe_path.stat().st_size
    if size < 1024 * 1024:
        return [f"ملف الـ exe صغير بشكل غير منطقي ({size} بايت): {exe_path}"]
    return []


def verify_output(output_dir, report_path=None, build_dir=None):
    """
    يفحص البناء ويتأكد إن الحزم المطلوبة اتجمّعت فعلاً.

    Nuitka بتحوّل موديولات البايثون الصافية كود جوه الـ exe، وبتكتب في
    main.dist ملفات للامتدادات المترجمة (‎.pyd/.so) والبيانات بس. يعني حزمة
    صافية زي openpyxl مالهاش أي أثر باسمها في main.dist وهي موجودة في البرنامج.
    عشان كده بنعتبر الحزمة موجودة لو ظهرت في أي دليل من التلاتة:

    - ``main.build``: موديولات اتكمّلت (module.<name>.c/.o) — الدليل المباشر.
    - تقرير Nuitka (``report_path``) لو موجود.
    - شجرة main.dist: للامتدادات والملفات المتنقولة.

    وبس لما التلاتة ميبانش فيهم حاجة، بنقول إنها ناقصة.
    """
    if output_dir is None:
        # وضع الملف الواحد: ممكن مفيش مجلد مخرجات نفحصه، والفحص بيكمّل من
        # تقرير Nuitka ومجلد البناء.
        from_report = packages_in_report(report_path) if report_path else None
        from_build = build_module_packages(build_dir) if build_dir else None
        missing = []
        for package in REQUIRED_IN_BUILD:
            if (from_build and package in from_build) or (from_report and package in from_report):
                continue
            missing.append(package)
        return missing

    output_dir = pathlib.Path(output_dir)
    if not output_dir.is_dir():
        return [f"مجلد المخرجات مش موجود: {output_dir}"]

    from_report = packages_in_report(report_path) if report_path else None
    from_build = build_module_packages(build_dir) if build_dir else None

    names = set()
    for item in output_dir.rglob("*"):
        names.add(item.name)
        names.add(item.stem)

    def present_in_dist(expected):
        """
        الحزمة ظاهرة باسمها في الشجرة؟

        الامتدادات المترجمة بتطلع باسم ``pyodbc.cp311-win_amd64.pyd`` مش
        ``pyodbc.pyd``، فالمطابقة الحرفية كانت بتقول «ناقصة» وهي موجودة.
        """
        if names & {expected, expected + ".pyd", expected + ".so", expected + ".dll", expected + ".py"}:
            return True
        prefix = expected + "."
        for name in names:
            if name.startswith(prefix) and name.rsplit(".", 1)[-1].lower() in ("pyd", "so", "dll"):
                return True
        return False

    missing = []
    for package, expected in REQUIRED_IN_BUILD.items():
        if from_build and package in from_build:
            continue
        if from_report and package in from_report:
            continue
        if present_in_dist(expected):
            continue
        missing.append(package)
    return missing


def forbidden_present(output_dir):
    """
    ملفات الإعدادات والأسرار اللي لقيناها في **جذر** المخرجات.

    الفحص على أول مستوى بس مقصود: دي الملفات اللي بتتحط جنب الـ exe، وأي
    ``config.json`` جوه حزمة تانية (مكتبة مثلاً) مش بتاعنا ومش خطر.
    """
    output_dir = pathlib.Path(output_dir)
    found = []
    for name in FORBIDDEN_IN_BUILD:
        if (output_dir / name).exists():
            found.append(name)
    return found


def data_files_in_output(output_dir):
    """ملفات البيانات الناقصة من جذر المخرجات."""
    output_dir = pathlib.Path(output_dir)
    return [name for name in DATA_FILES if not (output_dir / name).is_file()]


def dist_top_level(output_dir, limit=40):
    """أسماء أول مستوى في مجلد المخرجات — عشان رسالة الفشل تقول هي شافت إيه."""
    try:
        names = sorted(item.name for item in pathlib.Path(output_dir).iterdir())
    except OSError as exc:
        return [f"مش قادر أقرا {output_dir}: {exc}"]
    if len(names) > limit:
        names = names[:limit] + [f"... و{len(names) - limit} غيرهم"]
    return names


def missing_packages_message(output_dir, missing_packages):
    """
    رسالة فشل verify_output: الناقص، والرايات اللي اتبعتت، واللي موجود فعلاً.

    من غير التلاتة دول الرسالة بتقول «زوّد --include-package» حتى لما الراية
    تكون موجودة وواصلة — وده اللي بيضيّع وقت في تشخيص البناء.
    """
    flags = " ".join(f"--include-package={package}" for package in INCLUDE_PACKAGES)
    # في وضع الملف الواحد ممكن مفيش مجلد مخرجات، والفحص بيعتمد على التقرير
    where = pathlib.Path(output_dir).name if output_dir else ONEFILE_EXE_NAME
    listing = dist_top_level(output_dir) if output_dir else ["(مفيش مجلد مخرجات — وضع الملف الواحد)"]
    return (
        "البناء طلع ناقص — الحزم دي مش موجودة في "
        f"{where}: " + ", ".join(missing_packages) +
        "\n  دي حزم بتتحمّل بالاسم وقت التشغيل، فمن غيرها البرنامج بيفتح "
        "وبيقول «مكتبات ناقصة»." +
        f"\n  الرايات اللي اتبعتت لNuitka: {flags}" +
        f"\n  اللي موجود في {where} (أول مستوى): "
        + ", ".join(listing) +
        "\n  اللي اتفحص: مجلد البناء (موديولات متكمّلة)، وتقرير Nuitka، وشجرة "
        f"{where}" +
        "\n  قارن ده بلوج Nuitka فوق: لو فيه سطر Included للحزمة الناقصة "
        "يبقى Nuitka ضمّها وضاعت بعد كده، ولو مفيش سطر خالص يبقى الراية "
        "موصلتش أو الإصدار مختلف."
    )


def require_nuitka():
    """Nuitka لازم تكون متثبتة في نفس نسخة بايثون اللي بتشغّل السكربت."""
    if importlib.util.find_spec("nuitka") is None:
        raise BuildError(
            "Nuitka مش متثبتة في نسخة بايثون دي.\n"
            "ثبّتها في نفس النسخة اللي بتشغّل السكربت:\n"
            f"  {sys.executable} -m pip install nuitka"
        )


def pinned_nuitka_version(root=REPO_ROOT):
    """
    الإصدار المثبت لNuitka لو فيه ملف تثبيت.

    المشروع ده مالوش ``requirements-build.txt``، فالملف اختياري: لو حطيته في
    ``build/requirements-build.txt`` أو في جذر المستودع بسطر زي
    ``nuitka==2.7.12``، البناء هيمنع أي إصدار تاني.
    """
    for relative in ("build/requirements-build.txt", "requirements-build.txt"):
        path = pathlib.Path(root) / relative
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if line.lower().startswith("nuitka=="):
                return line.split("==", 1)[1].strip()
    return None


def installed_nuitka_version():
    try:
        return importlib.metadata.version("nuitka")
    except Exception:
        return None


def require_pinned_nuitka_version(root=REPO_ROOT):
    """
    إصدار Nuitka المثبت لازم يطابق المثبت في ملف التثبيت لو الملف موجود.

    إصدار مختلف معناه شكل مختلف لـmain.dist والـplugins، فالبناء مش زي البناء
    المعتاد ومش ينفع نقارنه بيه — وده بالظبط اللي بيخلي حزمة تختفي من غير
    سبب واضح. التنبيه مش كفاية، فبنوقف ونقول الإصدارين وأمر التثبيت.
    """
    pinned, installed = pinned_nuitka_version(root), installed_nuitka_version()
    if not pinned or not installed:
        return
    if pinned != installed:
        raise BuildError(
            f"إصدار Nuitka المثبت ({installed}) مختلف عن المثبت في ملف التثبيت "
            f"({pinned}).\n"
            "  البناء بإصدار تاني بيطلع بشكل مختلف، فمش بنكمّل. ثبّت المطلوب:\n"
            f'  {sys.executable} -m pip install "nuitka=={pinned}"'
        )


def preflight():
    """كل الفحوصات اللي لازم تعدّي قبل ما البناء يبدأ."""
    version, source = read_version()
    if version:
        print(f"الإصدار: {version} (من {source})")
    else:
        print("⚠️ مفيش إصدار معروف: مفيش version.py ولا VERSION في config.py.")

    missing = missing_inputs()
    if missing:
        raise BuildError(
            "ملفات البيانات المطلوبة مش موجودة في جذر المستودع:\n"
            + "\n".join(f"  - {name}  ({REPO_ROOT / name})" for name in missing)
        )

    absent = missing_modules(REQUIRED_MODULES)
    if absent:
        raise BuildError(
            "البناء مرفوض: الحزم دي لازم تكون متثبتة في نسخة بايثون اللي تبني "
            f"({sys.executable}): " + ", ".join(absent) +
            "\n  Nuitka بتتخطى أي --include-package مش موجودة بهدوء، فالنسخة "
            "تطلع ناقصة. ثبّتها في نفس النسخة دي:\n"
            f"  {install_hint(absent)}"
        )

    _present, absent_optional = optional_includes()
    if absent_optional:
        print(
            "⚠️ حزم اختيارية مش متثبتة فمش هتتضم للـ exe: " + ", ".join(absent_optional) +
            "\n  ممكن عرض العربي في ملفات PDF يطلع غير مضبوط. لو ده ظاهر، ثبّت الحزم دي:\n  "
            f"{install_hint(absent_optional)}"
        )

    require_nuitka()
    require_pinned_nuitka_version()
    if not pinned_nuitka_version():
        print(
            "ℹ️ مفيش ملف تثبيت لNuitka — البناء هيستخدم أي إصدار متثبت "
            f"({installed_nuitka_version() or 'غير معروف'})."
        )


def main(argv=None):
    utf8_console()
    parser = argparse.ArgumentParser(description="بناء exe نسخة الأدمن بـ Nuitka")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="اطبع أمر Nuitka واتأكد من المتطلبات من غير ما تبني",
    )
    parser.add_argument(
        "--onefile",
        action="store_true",
        help="ابني ملف exe واحد يشتغل من أي فولدر (--onefile) بدل مجلد main.dist",
    )
    args = parser.parse_args(argv)

    # السكربت بيشتغل من جذر المستودع مهما كان مكان التشغيل (دبل كليك مثلاً)
    os.chdir(REPO_ROOT)

    try:
        preflight()

        command = [sys.executable, "-m", "nuitka", *nuitka_argv(onefile=args.onefile)]
        print("هنشغّل الأمر ده:\n  " + " ".join(command))
        print(
            "مش داخل الـ exe بالتصميم: " + ", ".join(FORBIDDEN_IN_BUILD) +
            " — البرنامج بيقرا config.json من %LOCALAPPDATA%\\FGS_Smart_ETL\\، "
            ".env من مجلد التشغيل جنب الـ exe، وsys_grace.dat بيتكتب وقت التشغيل."
        )

        if args.dry_run:
            print("--dry-run: مفيش بناء اتعمل.")
            return 0

        completed = subprocess.run(command, cwd=str(REPO_ROOT))
        if completed.returncode != 0:
            raise BuildError(f"البناء فشل (كود الخروج {completed.returncode}).")

        report_path = REPO_ROOT / REPORT_FILE
        dist_path = REPO_ROOT / OUTPUT_DIR_NAME
        dist_dir = dist_path if dist_path.is_dir() else None
        exe_path = onefile_exe_path() if args.onefile else None

        if args.onefile:
            problems = verify_onefile_exe(exe_path)
            if problems:
                raise BuildError("\n".join(problems))
            size_mb = exe_path.stat().st_size / (1024 * 1024)
            print(f"المخرجات: {exe_path} ({size_mb:.1f} ميجابايت)")
        else:
            if dist_dir is None:
                raise BuildError(
                    f"مجلد المخرجات مش موجود ({dist_path}) — راجع لوج Nuitka فوق."
                )
            print(f"المخرجات: {dist_dir}")

        leaked = forbidden_present(dist_dir) if dist_dir else []
        if args.onefile:
            # مفيش مجلد نفحصه، فبندوّر على الأسرار جوه الـ exe نفسه من التقرير
            leaked += forbidden_in_report(report_path)
        if leaked:
            raise BuildError(
                "البناء اترفض بعد ما خلص: الملفات دي دخلت جوه المخرجات وهي "
                "ممنوعة: " + ", ".join(sorted(set(leaked))) +
                "\n  دي إعدادات وأسرار وحالة ترخيص محلية، ولازم تتقرا من جنب "
                "الـ exe مش تتحمل جواه. شيل راية --include-data-files بتاعتها."
            )

        if dist_dir:
            absent_data = data_files_in_output(dist_dir)
        else:
            report_files = data_files_in_report(report_path) or set()
            absent_data = [
                name for name in DATA_FILES
                if not any(path == name or path.endswith("/" + name) for path in report_files)
            ]
        if absent_data:
            raise BuildError(
                "ملفات البيانات دي مش موجودة في النسخة: "
                + ", ".join(absent_data) +
                "\n  من غيرها البرنامج بيفتح من غير شعار أو بيفشل في تصدير PDF."
            )

        missing_packages = verify_output(
            dist_dir, report_path, REPO_ROOT / BUILD_DIR_NAME
        )
        if missing_packages:
            raise BuildError(missing_packages_message(dist_dir, missing_packages))

        theme_problems = verify_customtkinter_themes(report_path, dist_dir)
        if theme_problems:
            raise BuildError("\n".join(theme_problems))

        print("✅ الحزم اللي بتتحمّل بالاسم موجودة في المخرجات: "
              + ", ".join(sorted(REQUIRED_IN_BUILD)))
        print("✅ ملفات البيانات الخمسة موجودة في النسخة.")
        print("✅ ثيمات customtkinter (blue/dark-blue/green) جوه النسخة.")
        print("✅ مفيش config.json ولا .env ولا sys_grace.dat جوه المخرجات.")
        if args.onefile:
            print(
                f"انقل {ONEFILE_EXE_NAME} لوحده لأي فولدر — مش محتاج أي ملفات جنبه، "
                "وملف الإعدادات لسه في %LOCALAPPDATA%\\FGS_Smart_ETL\\."
            )
        print(
            "متنساش: config.json لازم يكون في %LOCALAPPDATA%\\FGS_Smart_ETL\\ لكل مستخدم، "
            ".env جنب الـ exe على السيرفر، والبناء ده مش بيحملهم جواه بالتصميم."
        )
        return 0
    except BuildError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
