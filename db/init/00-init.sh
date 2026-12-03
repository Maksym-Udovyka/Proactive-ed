#!/bin/sh
# Выполняется один раз при первом старте на пустом томе.
# Порядок важен: сначала auth (создаёт auth.users), затем planning, progress и analytics.

apply_dir() {
    for f in "$1"/*.sql; do
        [ -e "$f" ] || continue
        echo "Applying $f"
        psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f "$f" || exit 1
    done
}

apply_dir /sql/auth
apply_dir /sql/planning
apply_dir /sql/progress
apply_dir /sql/analytics