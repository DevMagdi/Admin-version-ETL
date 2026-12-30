"""الهاش: نفس الصيغة القديمة بالحرف + أسرع."""
import hashlib

import pandas as pd

from etl import compute_row_hashes, md5_hexdigests


def legacy_hashes(df):
    """نسخة من كود etl.py القديم بالحرف (مرجع للمقارنة)."""
    str_sum = df.astype(str).apply(
        lambda x: x.str.strip().str.upper().str.replace(r'\.0$', '', regex=True)
    ).sum(axis=1).str.encode('utf-8')
    return [hashlib.md5(v).hexdigest() for v in str_sum]


def test_md5_matches_reference():
    values = [b"ABC", b"", b"  1 2 3  ", "نص عربي".encode("utf-8")]
    assert md5_hexdigests(values) == [hashlib.md5(v).hexdigest() for v in values]


def test_hashes_are_32_hex():
    out = md5_hexdigests([b"x"])
    assert len(out[0]) == 32
    int(out[0], 16)  # hex فقط


def test_row_hashes_match_legacy_implementation():
    df = pd.DataFrame({
        "CBR": [" 1 ", "1.0", " 12 ", "ABC", None],
        "CNAME": ["محمد", "محمد ", "ali", "ALI", ""],
        "CAMT": [100.0, 100, 0.5, "0.50", "nan"],
    })
    assert compute_row_hashes(df).tolist() == legacy_hashes(df)


def test_hash_is_independent_of_row_order_and_column_order():
    df = pd.DataFrame({"A": ["x", "y"], "B": ["1", "2"]})
    shuffled_rows = df.iloc[[1, 0]].reset_index(drop=True)
    assert compute_row_hashes(df).tolist()[1] == compute_row_hashes(shuffled_rows).tolist()[0]
    reordered = df[["B", "A"]]
    assert compute_row_hashes(df).tolist() != compute_row_hashes(reordered).tolist()


def test_numeric_text_normalisation_is_preserved():
    """1 و 1.0 بيدوا نفس الهاش (شيل .0$) — سلوك قديم لازم يفضل."""
    a = compute_row_hashes(pd.DataFrame({"C": [1.0]})).tolist()
    b = compute_row_hashes(pd.DataFrame({"C": ["1"]})).tolist()
    assert a == b


def test_arabic_and_whitespace_normalisation():
    a = compute_row_hashes(pd.DataFrame({"C": ["  محمد علي "]}))
    b = compute_row_hashes(pd.DataFrame({"C": ["محمد علي"]}))
    assert a.tolist() == b.tolist()
