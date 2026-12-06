from os import environ
from pathlib import Path

from fastapi.templating import Jinja2Templates

FRONTEND = Path(
    environ.get("DOGHOUSE_FRONTEND_DIR")
    or Path(__file__).resolve().parents[3] / "frontend"
)
templates = Jinja2Templates(directory=FRONTEND / "templates")
