#!/usr/bin/env bash
set -euo pipefail

image="${1:?Usage: check-image.sh IMAGE}"

docker run --rm --network none "$image" python -c '
import os
from doghouse.main import app
from doghouse.dashboard_server import app as dashboard
from doghouse.web_templates import FRONTEND, templates

assert os.getuid() == 10001
assert app.title == "Doghouse Monitor" and dashboard.openapi_url is None
assert (FRONTEND / "static" / "dashboard.css").is_file()
assert (FRONTEND / "static" / "login.css").is_file()
templates.get_template("dashboard.html")
templates.get_template("login.html")
'
docker run --rm --network none "$image" python -m doghouse.weather --help >/dev/null
docker run --rm --network none "$image" alembic upgrade heads --sql >/dev/null
