from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.exceptions import StructuredHTTPException
from app.data_access.session import close_db, init_db
from app.api.v1.router import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup / shutdown of the asyncpg connection pool."""
    await init_db()
    yield
    await close_db()


app = FastAPI(
    title="C12 Mini Project API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(StructuredHTTPException)
async def structured_exception_handler(_request: Request, exc: StructuredHTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.error_payload)

# ── CORS ──────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routes ────────────────────────────────────────────────────────────────────
app.include_router(router)
