from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation

csv.field_size_limit(10 * 1024 * 1024)

PRODUCT_COLUMNS = (
    'code',
    'product_name',
    'generic_name',
    'brands',
    'quantity',
    'brands_tags',
    'categories_tags',
    'countries_tags',
    'allergens_tags',
    'traces_tags',
    'ingredients_text',
    'nutriscore_grade',
    'nova_group',
    'ecoscore_grade',
    'completeness',
    'energy_kcal',
    'fat',
    'saturated_fat',
    'carbohydrates',
    'sugars',
    'fiber',
    'proteins',
    'salt',
    'image_url',
    'last_modified_t',
)

CSV_HEADERS = {
    'code': 'code',
    'product_name': 'product_name',
    'generic_name': 'generic_name',
    'brands': 'brands',
    'quantity': 'quantity',
    'brands_tags': 'brands_tags',
    'categories_tags': 'categories_tags',
    'countries_tags': 'countries_tags',
    'allergens_tags': 'allergens',
    'traces_tags': 'traces_tags',
    'ingredients_text': 'ingredients_text',
    'nutriscore_grade': 'nutriscore_grade',
    'nova_group': 'nova_group',
    'ecoscore_grade': 'ecoscore_grade',
    'completeness': 'completeness',
    'energy_kcal': 'energy-kcal_100g',
    'fat': 'fat_100g',
    'saturated_fat': 'saturated-fat_100g',
    'carbohydrates': 'carbohydrates_100g',
    'sugars': 'sugars_100g',
    'fiber': 'fiber_100g',
    'proteins': 'proteins_100g',
    'salt': 'salt_100g',
    'image_url': 'image_url',
    'last_modified_t': 'last_modified_t',
}

# The food CSV publishes allergens as text and does not include ecoscore_grade.
OPTIONAL_CSV_COLUMNS = {'ecoscore_grade'}
REQUIRED_CSV_HEADERS = tuple(
    header for column, header in CSV_HEADERS.items() if column not in OPTIONAL_CSV_COLUMNS
)

INTEGER_COLUMNS = {'nova_group', 'last_modified_t'}
INTEGER_LIMITS = {'nova_group': 2147483647, 'last_modified_t': 9223372036854775807}
DECIMAL_ABS_LIMIT = Decimal('1e10')
DECIMAL_COLUMNS = {
    'completeness',
    'energy_kcal',
    'fat',
    'saturated_fat',
    'carbohydrates',
    'sugars',
    'fiber',
    'proteins',
    'salt',
}
TAG_COLUMNS = (
    'brands_tags',
    'categories_tags',
    'countries_tags',
    'allergens_tags',
    'traces_tags',
)


def text_value(value: object) -> str | None:
    if value is None or isinstance(value, (list, dict)):
        return None
    text = str(value).replace('\x00', '').strip()
    return text or None


def tags_value(value: object) -> str | None:
    if isinstance(value, list):
        parts = [part for item in value if (part := text_value(item))]
        return ','.join(parts) or None
    return text_value(value)


def decimal_text(value: object) -> str | None:
    if value is None or isinstance(value, (list, dict)):
        return None
    text = str(value).strip()
    if text == '':
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if not number.is_finite() or abs(number) >= DECIMAL_ABS_LIMIT:
        return None
    return format(number, 'f')


def int_text(value: object, *, limit: int) -> str | None:
    if value is None or isinstance(value, (list, dict)):
        return None
    text = str(value).replace('\x00', '').strip()
    if text == '':
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if not number.is_finite():
        return None
    integer = int(number)
    if abs(integer) > limit:
        return None
    return str(integer)


def column_text(column: str, value: object) -> str | None:
    if column in INTEGER_COLUMNS:
        return int_text(value, limit=INTEGER_LIMITS[column])
    if column in DECIMAL_COLUMNS:
        return decimal_text(value)
    if column in TAG_COLUMNS:
        return tags_value(value)
    return text_value(value)


def row_from_csv(row: dict[str, str | None]) -> tuple[str | None, ...] | None:
    code = text_value(row.get('code'))
    if code is None:
        return None
    values: list[str | None] = []
    for column in PRODUCT_COLUMNS:
        if column == 'code':
            values.append(code)
            continue
        values.append(column_text(column, row.get(CSV_HEADERS[column])))
    return tuple(values)


def encode_copy_field(value: str | None) -> str:
    if value is None:
        return r'\N'
    if value == r'\N' or any(char in value for char in ('\t', '\n', '\r', '"')):
        return '"' + value.replace('"', '""') + '"'
    return value


def encode_copy_row(values: tuple[str | None, ...]) -> bytes:
    line = '\t'.join(encode_copy_field(value) for value in values)
    return f'{line}\n'.encode()


def missing_csv_headers(fieldnames: list[str] | None) -> list[str]:
    names = fieldnames or []
    return [header for header in REQUIRED_CSV_HEADERS if header not in names]
