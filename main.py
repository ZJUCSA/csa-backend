from fastapi import FastAPI

from misc.model import create_admin
from misc.schema_upgrade import ensure_schema_updates
from models import Base, engine
from models import venue  # noqa: F401 — register InterviewVenue table
from routes import init_app_routes


app = FastAPI(title="CsaBackend", version="0.1.0")

init_app_routes(app)

Base.metadata.create_all(bind=engine)
ensure_schema_updates()
create_admin()