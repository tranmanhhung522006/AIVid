#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
if ! .venv/bin/python -c 'import fastapi, uvicorn, PIL, psycopg'; then
    .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python launch_local.py
