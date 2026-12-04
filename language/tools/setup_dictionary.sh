#!/bin/sh
# Downloads Wiktionary's German entries (kaikki.org's export, about 100 MB) and builds the offline dictionary the app
# searches: language/.dict/dict.db (about 100 MB; the download is removed after). Takes about a minute.
# The app offers this on its Dictionary page; you can also run it yourself: sh language/tools/setup_dictionary.sh
set -e
cd "$(dirname "$0")/.."
exec "${PYTHON:-python3}" app/dictionary.py build "$@"
