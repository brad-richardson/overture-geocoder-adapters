#!/bin/bash
# Bring a running Nominatim up to date with a diff mounted at /changes (see the README).
# Searches keep working throughout.
set -euo pipefail
as_nominatim() { (cd "$PROJECT_DIR" && sudo -E -u nominatim "$@"); }
python="$(head -1 "$(command -v nominatim)" | cut -c3-)"

as_nominatim "$python" /opt/loader/update.py /changes
as_nominatim nominatim refresh --postcodes
as_nominatim nominatim index --threads "${THREADS:-4}"
# New categories need their phrases; existing ones are kept up to date by Nominatim itself.
[ ! -f /changes/phrases.csv ] || as_nominatim nominatim special-phrases --import-from-csv /changes/phrases.csv
