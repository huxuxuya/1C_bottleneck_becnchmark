#!/bin/sh
# Keep PostgreSQL for 1C's libpq isolated to psql; do not alter 1C binaries'
# shared-library lookup path.
export LD_LIBRARY_PATH="/opt/pgpro/1c-16/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
exec /opt/pgpro/1c-16/bin/psql "$@"
