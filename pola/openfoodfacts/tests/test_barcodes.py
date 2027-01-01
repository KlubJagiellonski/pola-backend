from pola.openfoodfacts.barcodes import barcode_key

POLISH = '5900102025473'
EAN8 = '20268190'
PADDED_EAN8 = '0000020268190'
PACK = '15900102025473'


def test_polish_ean13_keeps_every_digit():
    assert barcode_key(POLISH) == POLISH
    assert barcode_key(f' {POLISH} ') == POLISH


def test_padded_ean8_matches_the_short_code():
    assert barcode_key(EAN8) == barcode_key(PADDED_EAN8) == EAN8


def test_gtin14_indicator_zero_matches_the_unit():
    assert barcode_key('0' + POLISH) == POLISH


def test_gtin14_pack_stays_distinct_from_the_unit():
    assert barcode_key(PACK) == PACK
    assert barcode_key(PACK) != barcode_key(POLISH)


def test_non_digits_and_overlong_values_are_ignored():
    assert barcode_key('5900102025473x') is None
    assert barcode_key(None) is None
    assert barcode_key('') is None
    assert barcode_key('1' * 21) is None


def test_all_zeros_keep_a_zero_key():
    assert barcode_key('0000') == '0'
