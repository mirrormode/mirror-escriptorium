#!/bin/sh


echo "Waiting for postgres..."
while ! nc -z $SQL_HOST $SQL_PORT; do
    sleep 0.1
done
echo "PostgreSQL started"

# Migrations change the database schema for every container sharing it, so a
# container only runs them when asked to: set DJANGO_MIGRATE_ON_START=true on
# one service (docker-compose.yml does it for web), or run
# `python manage.py migrate` as a separate step of the deployment.
case "$(echo "${DJANGO_MIGRATE_ON_START:-false}" | tr '[:upper:]' '[:lower:]')" in
    true|1|yes)
        python manage.py migrate
        ;;
    *)
        echo "Skipping migrations (DJANGO_MIGRATE_ON_START is not set to true)"
        ;;
esac

# static files
python manage.py collectstatic --no-input

exec "$@"
