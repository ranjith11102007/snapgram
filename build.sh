#!/usr/bin/env bash
# Provider-agnostic build script for Render free web services.
# Runs dependency installation, static collection, the fail-closed production
# deploy check, and database migrations during the build (Render Free has no
# Shell and no pre-deploy command).
set -o errexit

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py check --settings=config.settings.production --deploy
python manage.py migrate --noinput --settings=config.settings.production
