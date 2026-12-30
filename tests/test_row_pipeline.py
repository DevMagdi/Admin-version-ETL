"""الـpipeline الكامل للصف (إصلاح الأسماء + التواريخ + التقريب + الهاش) مطابق للقديم."""
import datetime
import hashlib
import re

import numpy as np
import pandas as pd

import etl
from tests.legacy_names import legacy_fix_and_split

COLS = ["CNAME", "CDAT1", "CAMT", "CBR"]


def legacy_pipeline(df):
    """نسخة من خطوات run() القديمة بالحرف (fix_and_split على كل خلية)."""
    df = df.copy()
    df = df.map(legacy_fix_and_split)
    for col in df.columns:
        if 'date' in col.lower() or 'time' in col.lower() or col.upper().startswith('CDAT'):
            try:
                df[col] = pd.to_datetime(df[col], errors='coerce', dayfirst=True).dt.strftime('%Y-%m-%d')
                df[col] = df[col].fillna('')
            except Exception:
                pass
    for col in df.columns:
        if 'date' in col.lower():
            continue
        try:
            original_nans = df[col].isna().sum()
            s_numeric = pd.to_numeric(df[col], errors='coerce')
            if s_numeric.isna().sum() <= original_nans:
                if not s_numeric.isna().all():
                    df[col] = s_numeric.round(2)
        except Exception:
            pass
    return legacy_hashes(df)


def legacy_hashes(df):
    str_sum = df.astype(str).apply(
        lambda x: x.str.strip().str.upper().str.replace(r'\.0$', '', regex=True)
    ).sum(axis=1).str.encode('utf-8')
    return [hashlib.md5(v).hexdigest() for v in str_sum]


def new_pipeline(df):
    """نفس خطوات الكود الجديد: الإصلاح على أعمدة النصوص بس + الهاش الجديد."""
    df = df.copy()
    fix_cols = etl.columns_needing_name_fix(df)
    for col in fix_cols:
        df[col] = df[col].map(etl.fix_and_split)
    for col in df.columns:
        if 'date' in col.lower() or 'time' in col.lower() or col.upper().startswith('CDAT'):
            try:
                df[col] = pd.to_datetime(df[col], errors='coerce', dayfirst=True).dt.strftime('%Y-%m-%d')
                df[col] = df[col].fillna('')
            except Exception:
                pass
    for col in df.columns:
        if 'date' in col.lower():
            continue
        try:
            original_nans = df[col].isna().sum()
            s_numeric = pd.to_numeric(df[col], errors='coerce')
            if s_numeric.isna().sum() <= original_nans:
                if not s_numeric.isna().all():
                    df[col] = s_numeric.round(2)
        except Exception:
            pass
    return etl.compute_row_hashes(df).tolist()


def sample_frame():
    return pd.DataFrame({
        "CNAME": ["محمدعلي", "منةالله احمد", "Mohamed Ali", "عبد الله", "محمودعبده", "ãÍãÏ Úáí", None],
        "CDAT1": ["2024-01-05", "05/01/2024", None, "2023-12-31", "", "2024-02-29", "2024-13-01"],
        "CAMT": ["100.0", "100", "0.5", None, "1e20", " 7 ", "N/A"],
        "CBR": ["1", "2", "3", "4", "5", "6", "7"],
    })


def test_full_row_hash_matches_legacy_pipeline():
    df = sample_frame()
    assert new_pipeline(df) == legacy_pipeline(df)


def test_fix_and_split_matches_legacy_on_corpus():
    corpus = [
        "محمدعلي", "منةالله احمد", "عبد الله محمد", "  محمد   علي ", "محمدمحمود",
        "ABC DEF", "123", "", "نص / ق تبرع", "ãÍãÏ Úáí", "مريم", "احمدخالد",
        "x:y", "شركة/قاصر", "ال حسن", "1.0", "أحمد / م تبرع", "عبدالرحمن", "جلال", "بلال",
        "محمد  محمد", "None", "NULL",
    ]
    for text in corpus:
        assert etl.fix_and_split(text) == legacy_fix_and_split(text), text


def test_non_arabic_columns_are_untouched():
    df = pd.DataFrame({"A": ["ABC", "123", None], "B": ["محمدعلي", "x", "y"]})
    assert etl.columns_needing_name_fix(df) == ["B"]


def test_patterns_are_module_level_constants():
    assert isinstance(etl.PATTERN_AFTER, str) and isinstance(etl.PATTERN_BEFORE, str)
    assert "|" in etl.PATTERN_AFTER


def test_fix_name_column_matches_plain_map():
    df = pd.DataFrame({
        "CNAME": ["محمدعلي", "محمدعلي", "منةالله احمد", None, "ABC", "محمدعلي"],
    })
    expected = df["CNAME"].map(etl.fix_and_split)
    got = etl.fix_name_column(df["CNAME"])
    assert list(got) == list(expected)
    assert got.isna().sum() == 1


def test_numeric_columns_fall_back_to_processing_like_before():
    """عمود مش نصي بيتعالج زي القديم (مش بيتجاهل) عشان السلوك يفضل نفسه."""
    df = pd.DataFrame({"AMT": [1.0, 2.5]})
    assert etl.columns_needing_name_fix(df) == ["AMT"]
