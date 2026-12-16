from __future__ import annotations

import csv
import gzip
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from django.utils import timezone
from psycopg2 import Error as DatabaseError
from psycopg2.errors import LockNotAvailable, UndefinedTable

from pola.openfoodfacts.barcodes import barcode_key
from pola.openfoodfacts.database import (
    CatalogError,
    DatabaseTarget,
    connect,
    connect_readonly,
    describe_database,
)
from pola.openfoodfacts.http import file_sha256
from pola.openfoodfacts.parsing import (
    PRODUCT_COLUMNS,
    encode_copy_row,
    missing_csv_headers,
    row_from_csv,
)
from pola.openfoodfacts.schema import (
    IMPORT_SCHEMA,
    LIVE_SCHEMA,
    NEXT_SCHEMA,
    count_rows,
    create_next,
    drop_previous,
    fill_next_product,
    live_table_exists,
    pola_code_sql,
    previous_schema_exists,
    rename_live,
    require_catalog,
)

Progress = Callable[[int], None]
COPY_COLUMNS = ', '.join(PRODUCT_COLUMNS)
READ_ERRORS = (EOFError, gzip.BadGzipFile, csv.Error, OSError)


@dataclass(frozen=True)
class MatchStats:
    pola_codes: int
    ignored_codes: int
    csv_rows: int
    matched_rows: int
    matched_codes: int
    duplicate_rows: int
    unmatched_codes: tuple[str, ...]


@dataclass(frozen=True)
class ImportReport:
    barcode_database: str
    database: str
    source_file: str
    sha256: str
    stats: MatchStats
    published_rows: int | None
    dry_run: bool
    refusal: str | None


class MatchingCopy:
    """File-like CSV projection. ``read`` returns only rows whose barcode is in the database."""

    def __init__(self, path: Path, pola_by_key: dict[str, list[str]], progress: Progress | None = None) -> None:
        self.path = path
        self.pola_by_key = pola_by_key
        self.progress = progress
        self.csv_rows = 0
        self.matched_rows = 0
        self.duplicate_rows = 0
        self.matched_codes: set[str] = set()
        self._handle: gzip.GzipFile | None = None
        self._rows: Iterator[dict[str, str | None]] | None = None
        self._pending = b''

    def __enter__(self) -> MatchingCopy:
        self._handle = gzip.open(self.path, 'rt', encoding='utf-8-sig', newline='')
        reader = csv.DictReader(self._handle, delimiter='\t')
        missing = missing_csv_headers(list(reader.fieldnames or []))
        if missing:
            raise CatalogError('CSV is missing columns: ' + ', '.join(missing))
        self._rows = iter(reader)
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        if self._handle is not None:
            self._handle.close()

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = 1024 * 1024
        while len(self._pending) < size:
            try:
                raw_row = next(self._rows)  # type: ignore[arg-type]
            except StopIteration:
                break
            self.csv_rows += 1
            if self.progress is not None and self.csv_rows % 100_000 == 0:
                self.progress(self.csv_rows)
            projected = row_from_csv(raw_row)
            if projected is None or projected[0] is None:
                continue
            key = barcode_key(projected[0])
            pola_codes = self.pola_by_key.get(key) if key is not None else None
            if not pola_codes:
                continue
            for pola_code in pola_codes:
                if pola_code in self.matched_codes:
                    self.duplicate_rows += 1
                else:
                    self.matched_codes.add(pola_code)
                self.matched_rows += 1
                self._pending += encode_copy_row((pola_code, *projected[1:]))
        chunk = self._pending[:size]
        self._pending = self._pending[size:]
        return chunk


def import_csv(
    *,
    database_url: str,
    csv_path: Path,
    dry_run: bool,
    force: bool,
    report_path: Path | None,
    barcode_database_url: str | None = None,
    progress: Progress | None = None,
) -> ImportReport:
    if not csv_path.is_file():
        raise CatalogError(f'CSV file does not exist: {csv_path}')
    read_url = barcode_database_url or database_url
    barcodes = describe_database(read_url)
    database = describe_database(database_url)
    pola_by_key, ignored_codes = _load_barcodes(read_url)
    connection = connect(database_url)
    try:
        return _import_connection(
            connection,
            database=database,
            barcodes=barcodes,
            csv_path=csv_path,
            dry_run=dry_run,
            force=force,
            report_path=report_path,
            progress=progress,
            pola_by_key=pola_by_key,
            ignored_codes=ignored_codes,
        )
    finally:
        connection.close()


def _import_connection(
    connection,
    *,
    database: DatabaseTarget,
    barcodes: DatabaseTarget,
    csv_path: Path,
    dry_run: bool,
    force: bool,
    report_path: Path | None,
    progress: Progress | None,
    pola_by_key: dict[str, list[str]],
    ignored_codes: int,
) -> ImportReport:
    with connection:
        with connection.cursor() as cursor:
            require_catalog(cursor)
            live_rows = count_rows(cursor, LIVE_SCHEMA, 'product')
            if not dry_run and previous_schema_exists(cursor):
                message = (
                    f'{LIVE_SCHEMA}_previous already exists. The live schema was left in place. '
                    f'Drop {LIVE_SCHEMA}_previous after confirming {LIVE_SCHEMA}.product.'
                )
                _insert_run(
                    cursor,
                    started_at=timezone.now(),
                    source_file=csv_path.name,
                    sha256=None,
                    stats=None,
                    row_count=None,
                    status='failed',
                    error=message,
                )
                return _report(
                    barcodes,
                    database,
                    csv_path,
                    '',
                    _stats_from_codes(pola_by_key, ignored_codes),
                    None,
                    False,
                    message,
                )

    digest = file_sha256(csv_path)
    published: int | None = None
    try:
        with MatchingCopy(csv_path, pola_by_key, progress) as source:
            try:
                if dry_run:
                    _drain(source)
                    stats = _stats(source, pola_by_key, ignored_codes)
                else:
                    stats, published = _publish(
                        connection,
                        source=source,
                        csv_path=csv_path,
                        sha256=digest,
                        pola_by_key=pola_by_key,
                        ignored_codes=ignored_codes,
                        live_rows=live_rows,
                        force=force,
                    )
            except CatalogError as exc:
                stats = _stats(source, pola_by_key, ignored_codes)
                _write_unmatched(report_path, stats.unmatched_codes)
                return _report(barcodes, database, csv_path, digest, stats, None, dry_run, str(exc))
    except READ_ERRORS as exc:
        raise CatalogError(f'The CSV could not be read. The live schema was left in place. {exc}') from exc

    _write_unmatched(report_path, stats.unmatched_codes)
    if dry_run:
        return _report(
            barcodes,
            database,
            csv_path,
            digest,
            stats,
            None,
            True,
            _business_refusal(live_rows, stats, force),
        )

    with connection:
        with connection.cursor() as cursor:
            try:
                drop_previous(cursor)
            except DatabaseError as exc:
                raise CatalogError(
                    f'Published {published} rows into {LIVE_SCHEMA}.product. '
                    f'Drop {LIVE_SCHEMA}_previous after confirming that table. Database said: {exc}'
                ) from exc
    return _report(barcodes, database, csv_path, digest, stats, published, False, None)


def _publish(
    connection,
    *,
    source: MatchingCopy,
    csv_path: Path,
    sha256: str,
    pola_by_key: dict[str, list[str]],
    ignored_codes: int,
    live_rows: int,
    force: bool,
) -> tuple[MatchStats, int]:
    started_at = timezone.now()
    stats: MatchStats | None = None
    try:
        with connection:
            with connection.cursor() as cursor:
                create_next(cursor)
                cursor.copy_expert(_copy_sql(), source)
                stats = _stats(source, pola_by_key, ignored_codes)
                fill_next_product(cursor, COPY_COLUMNS)
                published = count_rows(cursor, NEXT_SCHEMA, 'product')
                if published != stats.matched_codes:
                    raise CatalogError(
                        'The load did not keep every matched barcode. The live schema was left in place.'
                    )
                refusal = _business_refusal(live_rows, stats, force)
                if refusal:
                    raise CatalogError(refusal)
                rename_live(cursor)
                _insert_run(
                    cursor,
                    started_at=started_at,
                    source_file=csv_path.name,
                    sha256=sha256,
                    stats=stats,
                    row_count=published,
                    status='success',
                    error=None,
                )
                return stats, published
    except CatalogError as exc:
        _record_failure(connection, csv_path, sha256, stats, str(exc))
        raise
    except LockNotAvailable as exc:
        _record_failure(connection, csv_path, sha256, stats, str(exc))
        raise CatalogError(
            'Could not rename the schemas within 5 seconds. The live schema was left in place.'
        ) from exc
    except DatabaseError as exc:
        _record_failure(connection, csv_path, sha256, stats, str(exc))
        text = str(exc)
        if NEXT_SCHEMA in text:
            raise CatalogError(
                f'{NEXT_SCHEMA} already exists. The live schema was left in place. '
                f'Drop {NEXT_SCHEMA} if it is an abandoned load.'
            ) from exc
        raise CatalogError(f'The live schema was left in place. {exc}') from exc
    except READ_ERRORS as exc:
        _record_failure(connection, csv_path, sha256, stats, str(exc))
        raise CatalogError(f'The CSV could not be read. The live schema was left in place. {exc}') from exc


def _drain(source: MatchingCopy) -> None:
    while source.read(1024 * 1024):
        continue


def _copy_sql() -> str:
    return (
        f'COPY {NEXT_SCHEMA}.product_load ({COPY_COLUMNS}) FROM STDIN '
        "WITH (FORMAT csv, DELIMITER E'\\t', NULL '\\N', QUOTE '\"')"
    )


def _load_barcodes(database_url: str) -> tuple[dict[str, list[str]], int]:
    connection = connect_readonly(database_url)
    try:
        with connection:
            with connection.cursor() as cursor:
                try:
                    return _pola_codes(cursor)
                except UndefinedTable as exc:
                    raise CatalogError('The barcode database has no Pola product table.') from exc
    finally:
        connection.close()


def _pola_codes(cursor) -> tuple[dict[str, list[str]], int]:
    cursor.execute(pola_code_sql())
    grouped: dict[str, list[str]] = {}
    ignored = 0
    for (code,) in cursor.fetchall():
        key = barcode_key(code)
        if key is None or not key.startswith('590'):
            ignored += 1
            continue
        grouped.setdefault(key, []).append(str(code))
    return grouped, ignored


def _stats(source: MatchingCopy, pola_by_key: dict[str, list[str]], ignored_codes: int) -> MatchStats:
    all_codes = [code for codes in pola_by_key.values() for code in codes]
    unmatched = tuple(sorted(code for code in all_codes if code not in source.matched_codes))
    return MatchStats(
        pola_codes=len(all_codes),
        ignored_codes=ignored_codes,
        csv_rows=source.csv_rows,
        matched_rows=source.matched_rows,
        matched_codes=len(source.matched_codes),
        duplicate_rows=source.duplicate_rows,
        unmatched_codes=unmatched,
    )


def _stats_from_codes(pola_by_key: dict[str, list[str]], ignored_codes: int) -> MatchStats:
    all_codes = tuple(sorted(code for codes in pola_by_key.values() for code in codes))
    return MatchStats(
        pola_codes=len(all_codes),
        ignored_codes=ignored_codes,
        csv_rows=0,
        matched_rows=0,
        matched_codes=0,
        duplicate_rows=0,
        unmatched_codes=all_codes,
    )


def _business_refusal(live_rows: int, stats: MatchStats, force: bool) -> str | None:
    if stats.matched_codes == 0:
        return 'No Pola barcodes matched the CSV. The live schema was left in place.'
    if live_rows > 0 and not force and stats.matched_codes * 2 < live_rows:
        return (
            f'The new table has {_rows(stats.matched_codes)} and the live table has {_rows(live_rows)}. '
            'Refusing to replace more than half of the live rows. Pass --force to publish this load.'
        )
    return None


def _rows(count: int) -> str:
    return f'{count} row' if count == 1 else f'{count} rows'


def _write_unmatched(path: Path | None, codes: tuple[str, ...]) -> None:
    if path is None:
        return
    text = '\n'.join(codes)
    if text:
        text += '\n'
    path.write_text(text, encoding='utf-8')


def _report(
    barcodes: DatabaseTarget,
    database: DatabaseTarget,
    csv_path: Path,
    sha256: str,
    stats: MatchStats,
    published_rows: int | None,
    dry_run: bool,
    refusal: str | None,
) -> ImportReport:
    return ImportReport(
        barcode_database=str(barcodes),
        database=str(database),
        source_file=csv_path.name,
        sha256=sha256,
        stats=stats,
        published_rows=published_rows,
        dry_run=dry_run,
        refusal=refusal,
    )


def format_report(report: ImportReport) -> str:
    stats = report.stats
    if report.dry_run:
        published = 'none (dry run)'
    elif report.published_rows is None:
        published = 'none'
    else:
        published = str(report.published_rows)
    lines = [
        f'Barcode database: {report.barcode_database}',
        f'Write database: {report.database}',
        f'File: {report.source_file}',
        f'SHA-256: {report.sha256}',
        f'Pola barcodes: {stats.pola_codes}',
        f'Ignored Pola values: {stats.ignored_codes}',
        f'CSV rows: {stats.csv_rows}',
        f'Matched CSV rows: {stats.matched_rows}',
        f'Duplicate CSV rows: {stats.duplicate_rows}',
        f'Distinct Pola barcodes matched: {stats.matched_codes}',
        f'Pola barcodes missing from the CSV: {len(stats.unmatched_codes)}',
        f'Published rows: {published}',
    ]
    if report.refusal:
        lines.append(f'Not published: {report.refusal}')
    return '\n'.join(lines)


def _record_failure(
    connection, csv_path: Path, sha256: str | None, stats: MatchStats | None, error: str
) -> None:
    try:
        with connection:
            with connection.cursor() as cursor:
                if not live_table_exists(cursor):
                    return
                _insert_run(
                    cursor,
                    started_at=timezone.now(),
                    source_file=csv_path.name,
                    sha256=sha256,
                    stats=stats,
                    row_count=None,
                    status='failed',
                    error=error,
                )
    except DatabaseError:
        return


def _insert_run(
    cursor,
    *,
    started_at,
    source_file: str,
    sha256: str | None,
    stats: MatchStats | None,
    row_count: int | None,
    status: str,
    error: str | None,
) -> None:
    cursor.execute(
        f'''
        INSERT INTO {IMPORT_SCHEMA}.load_run (
            started_at, finished_at, source_file, sha256,
            csv_row_count, pola_code_count, matched_code_count, row_count,
            status, error
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ''',
        [
            started_at,
            timezone.now(),
            source_file,
            sha256,
            None if stats is None else stats.csv_rows,
            None if stats is None else stats.pola_codes,
            None if stats is None else stats.matched_codes,
            row_count,
            status,
            error,
        ],
    )
