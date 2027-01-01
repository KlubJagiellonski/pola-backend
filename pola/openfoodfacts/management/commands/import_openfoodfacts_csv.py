import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from pola.openfoodfacts.database import CatalogError
from pola.openfoodfacts.loading import format_report, import_csv


class Command(BaseCommand):
    help = (
        'Copy Open Food Facts rows for barcodes from the barcode database into the write database. '
        'The live openfoodfacts schema is replaced only after the load finishes.'
    )

    def add_arguments(self, parser) -> None:
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument(
            '--database-url',
            default=None,
            help='Write database. The openfoodfacts schema is created here.',
        )
        group.add_argument(
            '--database-url-env',
            default=None,
            help='Name of the environment variable that holds the write database URL.',
        )
        barcodes = parser.add_mutually_exclusive_group()
        barcodes.add_argument(
            '--barcode-database-url',
            default=None,
            help='Database to SELECT product_product.code from. Defaults to the write database.',
        )
        barcodes.add_argument(
            '--barcode-database-url-env',
            default=None,
            help='Name of the environment variable that holds the barcode database URL.',
        )
        parser.add_argument('--csv', type=Path, required=True)
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument(
            '--force',
            action='store_true',
            help='Publish even when the new table has fewer than half the rows of the live table.',
        )
        parser.add_argument('--report', type=Path, default=None)

    def handle(self, *args, **options) -> None:
        database_url = _database_url(options['database_url'], options['database_url_env'])
        barcode_database_url = _optional_database_url(
            options['barcode_database_url'], options['barcode_database_url_env']
        )
        try:
            report = import_csv(
                database_url=database_url,
                barcode_database_url=barcode_database_url,
                csv_path=options['csv'],
                dry_run=options['dry_run'],
                force=options['force'],
                report_path=options['report'],
                progress=self._progress,
            )
        except CatalogError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(format_report(report))
        if options['report'] is not None and report.sha256:
            self.stdout.write(f'Unmatched barcodes written to {options["report"]}')
        if report.refusal:
            raise CommandError(report.refusal)

    def _progress(self, csv_rows: int) -> None:
        self.stdout.write(f'Read {csv_rows} CSV rows')
        self.stdout.flush()


def _database_url(database_url: str | None, database_url_env: str | None) -> str:
    if database_url_env:
        return _environment_url(database_url_env)
    if not database_url:
        raise CommandError('Pass --database-url or --database-url-env.')
    return database_url


def _optional_database_url(database_url: str | None, database_url_env: str | None) -> str | None:
    if database_url_env:
        return _environment_url(database_url_env)
    return database_url


def _environment_url(name: str) -> str:
    value = os.environ.get(name, '').strip()
    if value == '':
        raise CommandError(f'Environment variable {name} is empty.')
    return value
