#!/usr/bin/env bash
set -euo pipefail
if [ ! -f .env ]; then cp .env.example .env; echo "Created .env. Edit it before running this script."; exit 1; fi
docker compose up -d --build
docker compose ps
