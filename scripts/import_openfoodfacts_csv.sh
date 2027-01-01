#!/usr/bin/env bash
# Pobiera CSV Open Food Facts i kopiuje wiersze, których kody kreskowe są w Poli.
# Kody kreskowe są czytane z aplikacji Pola. Katalog zapisujemy do aplikacji docelowej.

set -euo pipefail

# Wartości domyślne. Zmień je przed uruchomieniem. Zostaw HEROKU_API_KEY puste, żeby użyć `heroku login`.
HEROKU_APP_ODCZYT_KODOW="pola-app"
HEROKU_APP_ZAPIS_KATALOGU="pola-staging"
HEROKU_API_KEY=""
CSV_PATH="/tmp/en.openfoodfacts.org.products.csv.gz"
PYTHON="python3"
DJANGO_SETTINGS_MODULE="pola.config.settings.tests"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

SKIP_DOWNLOAD=0
SKIP_IMPORT=0
for arg in "$@"; do
  case "$arg" in
    --skip-download)
      SKIP_DOWNLOAD=1
      ;;
    --skip-import)
      SKIP_IMPORT=1
      ;;
    -h|--help)
      echo "Użycie: $0 [--skip-download] [--skip-import]"
      echo "Czyta kody kreskowe z ${HEROKU_APP_ODCZYT_KODOW} i zapisuje openfoodfacts do ${HEROKU_APP_ZAPIS_KATALOGU}."
      exit 0
      ;;
    *)
      echo "Nieznany argument: ${arg}" >&2
      echo "Użycie: $0 [--skip-download] [--skip-import]" >&2
      exit 2
      ;;
  esac
done

if [[ "$HEROKU_APP_ZAPIS_KATALOGU" == "pola-app" ]]; then
  echo "Odmowa zapisu katalogu do pola-app." >&2
  exit 1
fi

if [[ -n "$HEROKU_API_KEY" ]]; then
  export HEROKU_API_KEY
fi

if [[ "$SKIP_DOWNLOAD" -eq 0 || "$SKIP_IMPORT" -eq 0 ]]; then
  if ! command -v "$PYTHON" >/dev/null; then
    echo "Brak pythona na ścieżce systemowej: ${PYTHON}" >&2
    exit 1
  fi
fi

if [[ "$SKIP_DOWNLOAD" -eq 1 ]]; then
  if [[ ! -f "$CSV_PATH" ]]; then
    echo "Brak pliku CSV: ${CSV_PATH}" >&2
    exit 1
  fi
  echo "Pomijam pobieranie. Używam ${CSV_PATH}"
else
  echo "Pobieranie CSV Open Food Facts. To może zająć około godziny."
  if [[ -e "$CSV_PATH" ]]; then
    backup="${CSV_PATH}.$(date +%Y%m%d-%H%M%S)"
    mv "$CSV_PATH" "$backup"
    echo "Zmieniono nazwę istniejącego CSV na ${backup}"
    if [[ -e "${CSV_PATH}.etag" ]]; then
      mv "${CSV_PATH}.etag" "${backup}.etag"
    fi
  fi
  "$PYTHON" manage.py download_openfoodfacts_csv --dest "$CSV_PATH"
fi

if [[ "$SKIP_IMPORT" -eq 1 ]]; then
  echo "Pomijam import."
  exit 0
fi

echo "Czytam kody kreskowe z ${HEROKU_APP_ODCZYT_KODOW}."
echo "Zapisuję pasujące produkty do ${HEROKU_APP_ZAPIS_KATALOGU}."

staging_config="$(heroku config --app "$HEROKU_APP_ZAPIS_KATALOGU" --shell)"
set -a
# shellcheck disable=SC1090
eval "$staging_config"
set +a
STAGING_DATABASE_URL="${DATABASE_URL:-}"
PROD_DATABASE_URL="$(heroku config:get DATABASE_URL --app "$HEROKU_APP_ODCZYT_KODOW")"
if [[ -z "$STAGING_DATABASE_URL" || -z "$PROD_DATABASE_URL" ]]; then
  echo "Nie udało się odczytać DATABASE_URL z Heroku." >&2
  exit 1
fi
if [[ "$STAGING_DATABASE_URL" == "$PROD_DATABASE_URL" ]]; then
  echo "Baza kodów kreskowych i baza zapisu są takie same. Odmowa importu." >&2
  exit 1
fi
export STAGING_DATABASE_URL PROD_DATABASE_URL
export DATABASE_URL="$STAGING_DATABASE_URL"
export DJANGO_SETTINGS_MODULE

"$PYTHON" manage.py migrate openfoodfacts
"$PYTHON" manage.py import_openfoodfacts_csv \
  --barcode-database-url-env PROD_DATABASE_URL \
  --database-url-env STAGING_DATABASE_URL \
  --csv "$CSV_PATH"
