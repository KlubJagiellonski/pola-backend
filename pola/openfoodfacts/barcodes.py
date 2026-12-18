from __future__ import annotations

MAX_BARCODE_LENGTH = 20


def barcode_key(value: object) -> str | None:
    """Key shared by a Pola code and an Open Food Facts code.

    Leading zeros are removed, so an 8-digit code and the same code padded to
    13 digits match. A Polish 590 EAN-13 has no leading zero, so it stays as
    written. A 14-digit pack code that starts with 1-8 has no leading zero
    either, so it stays distinct from the 13-digit unit.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text.isdigit() or len(text) > MAX_BARCODE_LENGTH:
        return None
    return text.lstrip('0') or '0'
