from __future__ import annotations

import re

from pola.openfoodfacts.database import CatalogError
from pola.product.models import Product

LIVE_SCHEMA = 'openfoodfacts'
IMPORT_SCHEMA = 'openfoodfacts_import'
NEXT_SCHEMA = 'openfoodfacts_next'
PREVIOUS_SCHEMA = 'openfoodfacts_previous'

_REQUIRED_TABLES = (
    (LIVE_SCHEMA, 'product'),
    (IMPORT_SCHEMA, 'product_template'),
    (IMPORT_SCHEMA, 'load_run'),
)


def pola_code_sql() -> str:
    table = Product._meta.db_table
    column = Product._meta.get_field('code').column
    return f'SELECT {_ident(column)} FROM {_ident(table)}'


def require_catalog(cursor) -> None:
    found = _tables(cursor)
    missing = [f'{schema}.{table}' for schema, table in _REQUIRED_TABLES if (schema, table) not in found]
    if missing:
        raise CatalogError(
            'This database has no Open Food Facts catalog tables. '
            'Run migrations on it before the import. Missing: ' + ', '.join(missing)
        )


def live_table_exists(cursor) -> bool:
    return (LIVE_SCHEMA, 'product') in _tables(cursor)


def previous_schema_exists(cursor) -> bool:
    cursor.execute('SELECT 1 FROM information_schema.schemata WHERE schema_name = %s', [PREVIOUS_SCHEMA])
    return cursor.fetchone() is not None


def create_next(cursor) -> None:
    cursor.execute(f'CREATE SCHEMA {_ident(NEXT_SCHEMA)}')
    cursor.execute(
        f'CREATE TABLE {_ident(NEXT_SCHEMA)}.product_load '
        f'(LIKE {_ident(IMPORT_SCHEMA)}.product_template INCLUDING DEFAULTS)'
    )
    cursor.execute(f'ALTER TABLE {_ident(NEXT_SCHEMA)}.product_load ADD COLUMN load_id bigserial')
    cursor.execute(
        f'CREATE TABLE {_ident(NEXT_SCHEMA)}.product '
        f'(LIKE {_ident(IMPORT_SCHEMA)}.product_template INCLUDING DEFAULTS)'
    )
    cursor.execute(f'ALTER TABLE {_ident(NEXT_SCHEMA)}.product ADD PRIMARY KEY (code)')


def count_rows(cursor, schema: str, table: str) -> int:
    cursor.execute(f'SELECT count(*) FROM {_ident(schema)}.{_ident(table)}')
    return int(cursor.fetchone()[0])


def fill_next_product(cursor, columns: str) -> None:
    cursor.execute(
        f'INSERT INTO {_ident(NEXT_SCHEMA)}.product ({columns}) '
        f'SELECT DISTINCT ON (code) {columns} '
        f'FROM {_ident(NEXT_SCHEMA)}.product_load '
        'ORDER BY code, last_modified_t DESC NULLS LAST, load_id DESC'
    )
    cursor.execute(f'DROP TABLE {_ident(NEXT_SCHEMA)}.product_load')


def rename_live(cursor) -> None:
    cursor.execute("SET LOCAL lock_timeout = '5s'")
    cursor.execute(f'ALTER SCHEMA {_ident(LIVE_SCHEMA)} RENAME TO {_ident(PREVIOUS_SCHEMA)}')
    cursor.execute(f'ALTER SCHEMA {_ident(NEXT_SCHEMA)} RENAME TO {_ident(LIVE_SCHEMA)}')


def drop_previous(cursor) -> None:
    cursor.execute(f'DROP SCHEMA IF EXISTS {_ident(PREVIOUS_SCHEMA)} CASCADE')


def _tables(cursor) -> set[tuple[str, str]]:
    cursor.execute(
        f'''
        SELECT table_schema, table_name
        FROM information_schema.tables
        WHERE table_schema IN ('{_ident(LIVE_SCHEMA)}', '{_ident(IMPORT_SCHEMA)}')
          AND table_name IN ('product', 'product_template', 'load_run')
        '''
    )
    return {(str(schema), str(table)) for schema, table in cursor.fetchall()}


def _ident(name: str) -> str:
    if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name) is None:
        raise RuntimeError(f'Unexpected SQL identifier: {name}')
    return name
