from pola.openfoodfacts.parsing import row_from_csv


def test_bad_nutrient_becomes_null_and_the_code_stays():
    row = row_from_csv({'code': '5900102025473', 'product_name': 'Milk', 'energy-kcal_100g': 'not-a-number'})

    assert row is not None
    assert row[0] == '5900102025473'
    assert row[1] == 'Milk'
    assert row[15] is None


def test_row_without_a_code_is_skipped():
    assert row_from_csv({'code': '   ', 'product_name': 'Milk'}) is None
