#!/bin/sh
set -e
# Bring the database schema up to date, load sample jobs only if SEED_SAMPLE_JOBS=true, then start the web server.
# gthread workers: a slow outside service (email, job APIs) ties up one thread, not the whole worker.
flask db upgrade
flask seed
exec gunicorn --bind "0.0.0.0:${PORT:-8000}" --worker-class gthread --workers "${WEB_CONCURRENCY:-2}" \
  --threads "${WEB_THREADS:-4}" --timeout 60 --access-logfile - run:app
