from xcp_storage.utils.check import is_str_integer, is_str_unsigned_integer

# ------------------------------------------------------------------------------
# `str.isdecimal`: on an instance or on the class, called or not.
# ------------------------------------------------------------------------------

def test_isdecimal(text: str) -> None:
    # ruleid: python-enforce-str-integer-helper
    text.isdecimal()
    # ruleid: python-enforce-str-integer-helper
    "12".isdecimal()
    # ruleid: python-enforce-str-integer-helper
    str.isdecimal(text)
    # ruleid: python-enforce-str-integer-helper
    check = text.isdecimal
    # ok: python-enforce-str-integer-helper
    is_str_unsigned_integer(text)
    # ok: python-enforce-str-integer-helper
    is_str_integer(text)
    # ok: python-enforce-str-integer-helper
    text.isalpha()

# ------------------------------------------------------------------------------
# `str.isdigit`: also accepts superscripts, read by no `int`.
# ------------------------------------------------------------------------------

def test_isdigit(text: str) -> None:
    # ruleid: python-enforce-str-integer-helper
    text.isdigit()
    # ruleid: python-enforce-str-integer-helper
    str.isdigit(text)
    # ok: python-enforce-str-integer-helper
    text.isalnum()

# ------------------------------------------------------------------------------
# `str.isnumeric`: also accepts fractions and numerals.
# ------------------------------------------------------------------------------

def test_isnumeric(text: str) -> None:
    # ruleid: python-enforce-str-integer-helper
    text.isnumeric()
    # ruleid: python-enforce-str-integer-helper
    str.isnumeric(text)
    # ok: python-enforce-str-integer-helper
    text.isspace()
