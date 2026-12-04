import csv
import gzip
import io
from pathlib import Path

import psycopg2
import pytest
from django.db import connection
from psycopg2.errors import ReadOnlySqlTransaction

from pola.openfoodfacts.database import CatalogError, connect_readonly
from pola.openfoodfacts.loading import import_csv
from pola.openfoodfacts.parsing import REQUIRED_CSV_HEADERS
from pola.product.models import Product

pytestmark = pytest.mark.django_db(transaction=True)

POLISH = '5900102025473'
EAN8 = '20268190'
PACK = '15900102025473'


@pytest.fixture(autouse=True)
def _empty_catalog(transactional_db):
    _restore()
    yield
    _restore()


def test_publish_keeps_pola_spellings_and_the_newer_duplicate(tmp_path: Path):
    Product.objects.create(code=POLISH, name='Polish')
    Product.objects.create(code=EAN8, name='Small')
    Product.objects.create(code='ABC', name='Ignored')
    Product.objects.create(code='0000000000099', name='Missing')
    csv_path = _catalog(
        tmp_path / 'first.csv.gz',
        [
            {'code': '0' + POLISH, 'product_name': 'Old', 'last_modified_t': '10'},
            {'code': POLISH, 'product_name': 'Say "hi"', 'last_modified_t': '20'},
            {'code': '00000' + EAN8, 'product_name': 'Small pack', 'last_modified_t': '5'},
            {'code': PACK, 'product_name': 'Case', 'last_modified_t': '30'},
        ],
    )

    report = import_csv(
        database_url=_database_url(),
        csv_path=csv_path,
        dry_run=False,
        force=False,
        report_path=tmp_path / 'missing.txt',
    )

    assert report.refusal is None
    assert report.published_rows == 2
    assert report.stats.ignored_codes == 1
    assert report.stats.duplicate_rows == 1
    assert report.stats.matched_codes == 2
    assert (tmp_path / 'missing.txt').read_text(encoding='utf-8').splitlines() == ['0000000000099']
    assert _products() == [(EAN8, 'Small pack'), (POLISH, 'Say "hi"')]
    assert _schema_names() == ['openfoodfacts', 'openfoodfacts_import']
    assert _runs() == [('success', None)]


def test_dry_run_writes_nothing(tmp_path: Path):
    Product.objects.create(code=POLISH, name='Polish')
    csv_path = _catalog(tmp_path / 'food.csv.gz', [{'code': POLISH, 'product_name': 'Milk'}])

    report = import_csv(
        database_url=_database_url(),
        csv_path=csv_path,
        dry_run=True,
        force=False,
        report_path=None,
    )

    assert report.dry_run is True
    assert report.refusal is None
    assert report.stats.matched_codes == 1
    assert _products() == []
    assert _runs() == []


def test_zero_matches_leave_the_live_schema(tmp_path: Path):
    Product.objects.create(code=POLISH, name='Polish')
    _insert_live([(POLISH, 'keep')])
    csv_path = _catalog(tmp_path / 'food.csv.gz', [{'code': '4000000000004', 'product_name': 'Other'}])

    report = import_csv(
        database_url=_database_url(),
        csv_path=csv_path,
        dry_run=False,
        force=False,
        report_path=None,
    )

    assert report.published_rows is None
    assert 'No Pola barcodes matched' in report.refusal
    assert _products() == [(POLISH, 'keep')]
    assert _runs() == [('failed', report.refusal)]
    assert 'openfoodfacts_next' not in _schema_names()


def test_second_load_replaces_the_schema(tmp_path: Path):
    Product.objects.create(code=POLISH, name='Polish')
    first = _catalog(tmp_path / 'first.csv.gz', [{'code': POLISH, 'product_name': 'Old', 'last_modified_t': '1'}])
    second = _catalog(tmp_path / 'second.csv.gz', [{'code': POLISH, 'product_name': 'New', 'last_modified_t': '2'}])
    kwargs = {
        'database_url': _database_url(),
        'dry_run': False,
        'force': False,
        'report_path': None,
    }

    import_csv(csv_path=first, **kwargs)
    report = import_csv(csv_path=second, **kwargs)

    assert report.published_rows == 1
    assert _products() == [(POLISH, 'New')]
    assert 'openfoodfacts_previous' not in _schema_names()
    assert [status for status, _error in _runs()] == ['success', 'success']


def test_smaller_load_is_refused_until_forced(tmp_path: Path):
    Product.objects.create(code=POLISH, name='Polish')
    _insert_live([(f'100000000000{index}', f'row {index}') for index in range(4)])
    csv_path = _catalog(tmp_path / 'food.csv.gz', [{'code': POLISH, 'product_name': 'Only'}])
    kwargs = {
        'database_url': _database_url(),
        'csv_path': csv_path,
        'dry_run': False,
        'report_path': None,
    }

    refused = import_csv(force=False, **kwargs)

    assert 'Pass --force' in refused.refusal
    assert len(_products()) == 4

    published = import_csv(force=True, **kwargs)

    assert published.published_rows == 1
    assert _products() == [(POLISH, 'Only')]


def test_existing_previous_schema_blocks_the_load(tmp_path: Path):
    Product.objects.create(code=POLISH, name='Polish')
    _insert_live([(POLISH, 'keep')])
    _execute('CREATE SCHEMA openfoodfacts_previous')
    csv_path = _catalog(tmp_path / 'food.csv.gz', [{'code': POLISH, 'product_name': 'New'}])

    report = import_csv(
        database_url=_database_url(),
        csv_path=csv_path,
        dry_run=False,
        force=False,
        report_path=None,
    )

    assert 'openfoodfacts_previous already exists' in report.refusal
    assert _products() == [(POLISH, 'keep')]


def test_broken_gzip_leaves_the_live_rows(tmp_path: Path):
    Product.objects.create(code=POLISH, name='Polish')
    _insert_live([(POLISH, 'keep')])
    csv_path = tmp_path / 'broken.csv.gz'
    csv_path.write_bytes(b'this is not gzip')

    try:
        report = import_csv(
            database_url=_database_url(),
            csv_path=csv_path,
            dry_run=False,
            force=False,
            report_path=None,
        )
    except CatalogError as exc:
        assert 'could not be read' in str(exc)
    else:
        assert report.refusal is not None
        assert 'could not be read' in report.refusal

    assert _products() == [(POLISH, 'keep')]


def test_barcodes_come_from_the_barcode_database(tmp_path: Path):
    Product.objects.create(code=EAN8, name='Only on the write database')
    barcode_name = 'pola_off_barcode_source'
    _drop_database(barcode_name)
    _execute(f'CREATE DATABASE {barcode_name}')
    barcode_url = _database_url_for(barcode_name)
    try:
        _execute_on(barcode_url, 'CREATE TABLE product_product (code varchar(20) PRIMARY KEY)')
        _execute_on(barcode_url, 'INSERT INTO product_product (code) VALUES (%s)', [POLISH])
        _assert_readonly(barcode_url)
        csv_path = _catalog(
            tmp_path / 'food.csv.gz',
            [
                {'code': POLISH, 'product_name': 'From prod'},
                {'code': EAN8, 'product_name': 'From the write database'},
            ],
        )
        report = import_csv(
            database_url=_database_url(),
            barcode_database_url=barcode_url,
            csv_path=csv_path,
            dry_run=False,
            force=False,
            report_path=None,
        )
    finally:
        _drop_database(barcode_name)

    assert report.refusal is None
    assert report.published_rows == 1
    assert barcode_name in report.barcode_database
    assert _products() == [(POLISH, 'From prod')]


def test_connection_error_hides_the_password(tmp_path: Path):
    csv_path = tmp_path / 'food.csv.gz'
    csv_path.write_bytes(b'unused')

    with pytest.raises(CatalogError) as caught:
        import_csv(
            database_url='postgresql://user:super-secret-password@127.0.0.1:1/none',
            csv_path=csv_path,
            dry_run=True,
            force=False,
            report_path=None,
        )

    assert 'super-secret-password' not in str(caught.value)


def _catalog(path: Path, rows: list[dict[str, str]]) -> Path:
    fieldnames = list(REQUIRED_CSV_HEADERS)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, delimiter='\t', lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({name: row.get(name, '') for name in fieldnames})
    with gzip.open(path, 'wt', encoding='utf-8', newline='') as handle:
        handle.write(buffer.getvalue())
    return path


def _database_url() -> str:
    return _database_url_for(connection.settings_dict['NAME'])


def _database_url_for(name: str) -> str:
    settings = connection.settings_dict
    parts = [f'dbname={name}']
    if settings.get('USER'):
        parts.append(f"user={settings['USER']}")
    if settings.get('PASSWORD'):
        parts.append(f"password={settings['PASSWORD']}")
    if settings.get('HOST'):
        parts.append(f"host={settings['HOST']}")
    if settings.get('PORT'):
        parts.append(f"port={settings['PORT']}")
    return ' '.join(parts)


def _connect():
    return psycopg2.connect(_database_url())


def _products() -> list[tuple[str, str | None]]:
    return _fetch('SELECT code, product_name FROM openfoodfacts.product ORDER BY code')


def _runs() -> list[tuple[str, str | None]]:
    return _fetch('SELECT status, error FROM openfoodfacts_import.load_run ORDER BY id')


def _schema_names() -> list[str]:
    rows = _fetch(
        "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'openfoodfacts%' ORDER BY nspname"
    )
    return [name for (name,) in rows]


def _insert_live(rows: list[tuple[str, str]]) -> None:
    _execute(
        'INSERT INTO openfoodfacts.product (code, product_name) VALUES '
        + ', '.join(['(%s, %s)'] * len(rows)),
        [value for row in rows for value in row],
    )


def _execute(sql: str, params=None) -> None:
    _execute_on(_database_url(), sql, params)


def _execute_on(database_url: str, sql: str, params=None) -> None:
    conn = psycopg2.connect(database_url)
    try:
        conn.autocommit = True
        with conn.cursor() as cursor:
            cursor.execute(sql, params)
    finally:
        conn.close()


def _drop_database(name: str) -> None:
    conn = _connect()
    try:
        conn.autocommit = True
        with conn.cursor() as cursor:
            cursor.execute(
                '''
                SELECT pg_terminate_backend(pid)
                FROM pg_stat_activity
                WHERE datname = %s AND pid <> pg_backend_pid()
                ''',
                [name],
            )
            cursor.execute(f'DROP DATABASE IF EXISTS {name}')
    finally:
        conn.close()


def _assert_readonly(database_url: str) -> None:
    conn = connect_readonly(database_url)
    try:
        with pytest.raises(ReadOnlySqlTransaction):
            with conn:
                with conn.cursor() as cursor:
                    cursor.execute("INSERT INTO product_product (code) VALUES ('1')")
    finally:
        conn.close()


def _fetch(sql: str):
    conn = _connect()
    try:
        with conn:
            with conn.cursor() as cursor:
                cursor.execute(sql)
                return cursor.fetchall()
    finally:
        conn.close()


def _restore() -> None:
    conn = _connect()
    try:
        conn.autocommit = True
        with conn.cursor() as cursor:
            cursor.execute('DROP SCHEMA IF EXISTS openfoodfacts_next CASCADE')
            cursor.execute('DROP SCHEMA IF EXISTS openfoodfacts_previous CASCADE')
            cursor.execute(
                '''
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'openfoodfacts' AND table_name = 'product'
                )
                '''
            )
            if not cursor.fetchone()[0]:
                cursor.execute('CREATE SCHEMA IF NOT EXISTS openfoodfacts')
                cursor.execute(
                    'CREATE TABLE openfoodfacts.product '
                    '(LIKE openfoodfacts_import.product_template INCLUDING DEFAULTS)'
                )
                cursor.execute('ALTER TABLE openfoodfacts.product ADD PRIMARY KEY (code)')
            else:
                cursor.execute('TRUNCATE openfoodfacts.product')
            cursor.execute('TRUNCATE openfoodfacts_import.load_run RESTART IDENTITY')
    finally:
        conn.close()
