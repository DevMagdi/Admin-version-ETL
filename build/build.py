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
    build\\build.cmd                      (دبل كليك على ويندوز)
    python build\\build.py                (من جذر المستودع)
    python build\\build.py --dry-run      (يطبع الأمر ويتأكد من المتطلبات من غير بناء)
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


def nuitka_argv(root=REPO_ROOT):
    """
    رايات Nuitka للمشروع ده. الترتيب متسيب مقصوداً: أي تغيير هنا تغيير في
    شكل البناء.
    """
    present, _absent = optional_includes()
    return [
        # نسخة مستقلة فيها بايثون والمكتبات — السيرفر مش محتاج بايثون متثبت
        "--standalone",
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
    return (
        "البناء طلع ناقص — الحزم دي مش موجودة في "
        f"{pathlib.Path(output_dir).name}: " + ", ".join(missing_packages) +
        "\n  دي حزم بتتحمّل بالاسم وقت التشغيل، فمن غيرها البرنامج بيفتح "
        "وبيقول «مكتبات ناقصة»." +
        f"\n  الرايات اللي اتبعتت لNuitka: {flags}" +
        f"\n  اللي موجود في {pathlib.Path(output_dir).name} (أول مستوى): "
        + ", ".join(dist_top_level(output_dir)) +
        "\n  اللي اتفحص: مجلد البناء (موديولات متكمّلة)، وتقرير Nuitka، وشجرة "
        f"{pathlib.Path(output_dir).name}" +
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
    args = parser.parse_args(argv)

    # السكربت بيشتغل من جذر المستودع مهما كان مكان التشغيل (دبل كليك مثلاً)
    os.chdir(REPO_ROOT)

    try:
        preflight()

        command = [sys.executable, "-m", "nuitka", *nuitka_argv()]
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

        output = REPO_ROOT / OUTPUT_DIR_NAME
        if not output.is_dir():
            raise BuildError(
                f"مجلد المخرجات مش موجود ({output}) — راجع لوج Nuitka فوق."
            )
        print(f"المخرجات: {output}")

        leaked = forbidden_present(output)
        if leaked:
            raise BuildError(
                "البناء اترفض بعد ما خلص: الملفات دي دخلت جوه المخرجات وهي "
                "ممنوعة: " + ", ".join(leaked) +
                "\n  دي إعدادات وأسرار وحالة ترخيص محلية، ولازم تتقرا من جنب "
                "الـ exe مش تتحمل جواه. شيل راية --include-data-files بتاعتها."
            )

        absent_data = data_files_in_output(output)
        if absent_data:
            raise BuildError(
                "ملفات البيانات دي مش موجودة في جذر المخرجات: "
                + ", ".join(absent_data) +
                "\n  من غيرها البرنامج بيفتح من غير شعار أو بيفشل في تصدير PDF."
            )

        missing_packages = verify_output(
            output, REPO_ROOT / REPORT_FILE, REPO_ROOT / BUILD_DIR_NAME
        )
        if missing_packages:
            raise BuildError(missing_packages_message(output, missing_packages))

        print("✅ الحزم اللي بتتحمّل بالاسم موجودة في المخرجات: "
              + ", ".join(sorted(REQUIRED_IN_BUILD)))
        print("✅ ملفات البيانات الخمسة موجودة في جذر المخرجات.")
        print("✅ مفيش config.json ولا .env ولا sys_grace.dat جوه المخرجات.")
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
