from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from pola.openfoodfacts.http import CSV_URL, fetch_bytes, file_sha256


class Command(BaseCommand):
    help = 'Download the Open Food Facts food CSV. This does not touch a database.'

    def add_arguments(self, parser) -> None:
        parser.add_argument('--dest', type=Path, required=True)

    def handle(self, *args, **options) -> None:
        dest = options['dest']
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            fetch_bytes(CSV_URL, dest)
        except OSError as exc:
            raise CommandError(f'Download failed: {exc}') from exc
        digest = file_sha256(dest)
        self.stdout.write(f'Downloaded {dest} ({dest.stat().st_size} bytes)')
        self.stdout.write(f'SHA-256: {digest}')
