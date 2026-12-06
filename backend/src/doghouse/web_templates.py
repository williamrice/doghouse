from pathlib import Path

from fastapi.templating import Jinja2Templates

FRONTEND = Path(__file__).resolve().parents[3] / "frontend"
templates = Jinja2Templates(directory=FRONTEND / "templates")
