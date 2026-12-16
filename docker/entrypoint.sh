#!/bin/bash
# Import once from /load/place.csv, then hand over to the image's own start script.
set -euo pipefail
done_marker=/var/lib/postgresql/16/main/import-finished
as_nominatim() { (cd "$PROJECT_DIR" && sudo -E -u nominatim "$@"); }

if [ ! -f "$done_marker" ]; then
  touch /tmp/unused.osm
  PBF_PATH=/tmp/unused.osm /app/config.sh   # the image insists on a path; it is never read
  id nominatim >/dev/null 2>&1 || useradd -m nominatim
  [ -f /var/lib/postgresql/16/main/PG_VERSION ] || {
    chown postgres:postgres /var/lib/postgresql/16/main
    sudo -u postgres /usr/lib/postgresql/16/bin/initdb -D /var/lib/postgresql/16/main; }
  service postgresql start
  sudo -u postgres createuser -s nominatim || true
  sudo -u postgres createuser -SDR www-data || true
  sudo -u postgres psql -qc "ALTER USER nominatim PASSWORD '$NOMINATIM_PASSWORD'" \
                        -qc "ALTER USER \"www-data\" PASSWORD '$NOMINATIM_PASSWORD'"
  sudo -u postgres dropdb --if-exists nominatim
  chown -R nominatim:nominatim "$PROJECT_DIR"

  as_nominatim nominatim import --prepare-database
  as_nominatim "$(head -1 "$(command -v nominatim)" | cut -c3-)" /opt/loader/bootstrap.py /load/place.csv
  as_nominatim nominatim import --continue load-data --offline --threads "${THREADS:-4}"
  as_nominatim nominatim index --threads "${THREADS:-4}"
  # "restaurant in Vaduz": phrases for the categories in this load
  [ ! -f /load/phrases.csv ] || as_nominatim nominatim special-phrases --import-from-csv /load/phrases.csv
  as_nominatim nominatim admin --check-database || echo "check-database reported problems (see above)"
  service postgresql stop
  touch "$done_marker"
fi
export PBF_PATH=/tmp/unused.osm
exec /app/start.sh
