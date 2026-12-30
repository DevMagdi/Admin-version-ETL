# -*- coding: utf-8 -*-
"""
اختبارات مسارات ملفات البيانات (شعار/خط) ووضع --onefile في سكربت البناء.

مش بنحتاج Nuitka ولا ويندوز هنا: بنحاكي أشكال التشغيل التلاتة (تطوير،
standalone، onefile) وبندي سكربت البناء تقرير Nuitka جاهز.
"""
import ast
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

import utils


def _load_build_module():
    spec = importlib.util.spec_from_file_location("fgs_build_script", REPO_ROOT / "build" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = _load_build_module()


def _compiled(containing_dir, original_argv0=None):
    """شكل __compiled__ بتاع Nuitka من اللي الكود بيقراه."""
    return SimpleNamespace(containing_dir=str(containing_dir), original_argv0=original_argv0)


# =========================================================
# utils: مسار ملفات البيانات في التلات وضعيات
# =========================================================
def test_dev_mode_reads_from_source_dir(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert utils.get_app_dir() == str(REPO_ROOT)
    assert utils.resource_path("logo.png") == str(REPO_ROOT / "logo.png")


def test_standalone_reads_from_exe_folder(monkeypatch, tmp_path):
    dist = tmp_path / "main.dist"
    dist.mkdir()
    (dist / "logo.png").write_bytes(b"png")
    monkeypatch.setattr(utils, "__compiled__", _compiled(tmp_path), raising=False)
    monkeypatch.setattr(sys, "argv", [str(dist / "main.exe")])

    assert utils.get_app_dir() == str(dist)
    assert utils.resource_path("logo.png") == str(dist / "logo.png")


def test_onefile_reads_from_extraction_dir_not_exe_folder(monkeypatch, tmp_path):
    """ده بالظبط اللي كان بيقع: في onefile الملفات مش جنب الـ exe."""
    extract = tmp_path / "onefile_extract"
    extract.mkdir()
    (extract / "logo.png").write_bytes(b"png")
    (extract / "Amiri-Regular.ttf").write_bytes(b"ttf")
    exe_dir = tmp_path / "Desktop"
    exe_dir.mkdir()
    exe = exe_dir / "main.exe"
    exe.write_bytes(b"exe")

    monkeypatch.setattr(utils, "__compiled__", _compiled(extract, str(exe)), raising=False)
    # Nuitka بيحوّل argv[0] لمسار الملف المؤقت جوه مجلد التفكيك
    monkeypatch.setattr(sys, "argv", [str(extract / "main.exe")])

    assert utils.get_app_dir() == str(exe_dir)
    assert utils.resource_path("logo.png") == str(extract / "logo.png")
    assert utils.resource_path("Amiri-Regular.ttf") == str(extract / "Amiri-Regular.ttf")


def test_find_resource_returns_first_existing_or_none(monkeypatch, tmp_path):
    (tmp_path / "only_here.dat").write_bytes(b"dat")
    monkeypatch.setattr(utils, "__compiled__", _compiled(tmp_path), raising=False)
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "main.exe")])

    # الأسماء بتتجرّب بالترتيب، وأول اسم موجود في أي مكان هو اللي بيرجع
    assert utils.find_resource("absent.dat", "only_here.dat") == str(tmp_path / "only_here.dat")
    assert utils.find_resource("nothing.png") is None


def test_missing_file_still_returns_usable_path(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    path = utils.resource_path("nope.png")
    assert os.path.isabs(path)
    assert path.endswith("nope.png")


# =========================================================
# build/build.py: وضع الملف الواحد
# =========================================================
def test_standalone_argv_unchanged_by_default():
    argv = build.nuitka_argv()
    assert "--standalone" in argv
    assert "--onefile" not in argv


def test_onefile_argv_replaces_standalone():
    argv = build.nuitka_argv(onefile=True)
    assert "--onefile" in argv
    assert "--standalone" not in argv
    # نفس رايات البيانات والحزم في الوضعين
    for flag in ("--include-package=customtkinter", "--include-package-data=customtkinter"):
        assert flag in argv
    for name in build.DATA_FILES:
        assert f"--include-data-files={name}={name}" in argv
    assert argv[-1] == "main.py"


def _write_report(path, themes=True, modules=("pyodbc", "sqlalchemy", "openpyxl"), extra=()):
    rows = [f'  <module name="{name}"/>' for name in modules]
    if themes:
        for theme in build.CUSTOMTKINTER_THEMES:
            rows.append(
                f'  <data_file name="customtkinter/assets/themes/{theme}" size="100" tags=""/>'
            )
    for name in extra:
        rows.append(f'  <data_file name="{name}" size="10" tags=""/>')
    path.write_text("<nuitka-compilation-report>\n" + "\n".join(rows) + "\n</nuitka-compilation-report>",
                    encoding="utf-8")
    return path


def test_themes_found_in_report(tmp_path):
    report = _write_report(tmp_path / "report.xml")
    assert build.verify_customtkinter_themes(report) == []


def test_missing_theme_in_report_fails(tmp_path):
    report = tmp_path / "report.xml"
    report.write_text(
        '<nuitka-compilation-report>\n  <data_file name="customtkinter/assets/themes/blue.json"/>\n'
        "</nuitka-compilation-report>",
        encoding="utf-8",
    )
    problems = build.verify_customtkinter_themes(report)
    assert problems
    assert "dark-blue.json" in problems[0] and "green.json" in problems[0]
    # ده فشل حقيقي مش «مش قادر أتأكد»
    assert "مش قادر" not in problems[0]


def test_no_evidence_at_all_is_not_a_pass(tmp_path):
    problems = build.verify_customtkinter_themes(tmp_path / "missing.xml", None)
    assert problems
    assert "مش قادر" in problems[0]


def test_themes_found_in_dist_when_report_missing(tmp_path):
    dist = tmp_path / "main.dist"
    themes = dist / "customtkinter" / "assets" / "themes"
    themes.mkdir(parents=True)
    for theme in build.CUSTOMTKINTER_THEMES:
        (themes / theme).write_text("{}", encoding="utf-8")
    assert build.verify_customtkinter_themes(tmp_path / "missing.xml", dist) == []


def test_forbidden_files_detected_inside_exe_report(tmp_path):
    report = _write_report(tmp_path / "report.xml", extra=("config.json", "sys_grace.dat"))
    found = build.forbidden_in_report(report)
    assert "config.json" in found and "sys_grace.dat" in found


def test_onefile_exe_checks(tmp_path):
    missing = tmp_path / "main.exe"
    assert build.verify_onefile_exe(missing)

    small = tmp_path / "small.exe"
    small.write_bytes(b"x" * 1024)
    assert build.verify_onefile_exe(small)

    good = tmp_path / "main.exe"
    good.write_bytes(b"x" * (2 * 1024 * 1024))
    assert build.verify_onefile_exe(good) == []


def test_verify_output_without_dist_dir_uses_report(tmp_path):
    report = _write_report(tmp_path / "report.xml")
    assert build.verify_output(None, report, None) == []
    assert build.verify_output(None, None, None)  # مفيش دليل = مش ناجح


def test_missing_packages_message_handles_onefile(tmp_path):
    message = build.missing_packages_message(None, ["pyodbc"])
    assert build.ONEFILE_EXE_NAME in message
    assert "pyodbc" in message


def test_config_stays_out_of_the_exe():
    """config.json مش بيتحط كملف بيانات، وبيتقرا من LOCALAPPDATA."""
    argv = build.nuitka_argv(onefile=True)
    assert not any("config.json" in flag for flag in argv)
    assert "config.json" in build.FORBIDDEN_IN_BUILD


# =========================================================
# main.py: نقطة دخول واحدة بس، وبعد ما الـ excepthook يتظبط
# =========================================================
def test_main_py_has_one_main_block_after_excepthook():
    """
    main.py كان فيه بلوك __main__ مكرر: التطبيق بيقفل وبيفتح تاني، والنسخة
    التانية بتقرا config.json من جنب الـ exe بدل %LOCALAPPDATA%.
    """
    source = (REPO_ROOT / "main.py").read_text(encoding="utf-8")
    guard = 'if __name__ == "__main__":'
    hook = "sys.excepthook = global_exception_handler"

    assert source.count(guard) == 1, "main.py فيه أكتر من بلوك __main__"
    assert source.count(hook) == 1, "main.py بيظبط sys.excepthook أكتر من مرة"
    assert source.index(hook) < source.index(guard), "الـ excepthook لازم يتظبط قبل بلوك __main__"

    tree = ast.parse(source)
    guards = [
        node for node in tree.body
        if isinstance(node, ast.If) and "__main__" in ast.dump(node.test)
    ]
    assert len(guards) == 1, "لازم بلوك __main__ واحد على مستوى الموديول"

    # مفيش تشغيل للتطبيق قبل الـ excepthook
    before_hook = source[: source.index(hook)]
    assert "app.mainloop()" not in before_hook
    assert "FGSApp(" not in before_hook
