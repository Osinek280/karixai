from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from karix.db import close_pool, migrate, transaction
from karix.decisions import router as decisions
from karix.errors import NotFound, UserError
from karix.notify import router as notices
from karix.people import router as people
from karix.platforms import PlatformError
from karix.products import router as products
from karix.queue import KINDS, enqueue
from karix.searches import router as searches
from karix.sending import router as sending
from karix.settings import router as settings
from karix.talks import router as conversations

# The panel has no sign-in. These checks stop other websites open in the same
# browser from using it behind the user's back.
LOCAL_HOSTS = {"localhost", "127.0.0.1", "testserver", "api"}


@asynccontextmanager
async def lifespan(_):
    migrate()
    yield
    close_pool()


app = FastAPI(title="karixai", lifespan=lifespan, docs_url=None, redoc_url=None)

for router in (
    settings,
    products,
    searches,
    people,
    sending,
    conversations,
    decisions,
    notices,
):
    app.include_router(router)


def host_of(value: str) -> str:
    return value.split("//")[-1].split("/")[0].rsplit(":", 1)[0]


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if host_of(request.headers.get("host", "")) not in LOCAL_HOSTS or (
        origin and host_of(origin) not in LOCAL_HOSTS
    ):
        return JSONResponse({"detail": "Niedozwolone źródło żądania."}, 403)
    return await call_next(request)


@app.exception_handler(UserError)
async def user_error(_, exc: UserError):
    return JSONResponse({"detail": str(exc)}, exc.status)


@app.exception_handler(PlatformError)
async def platform_error(_, exc: PlatformError):
    return JSONResponse({"detail": str(exc)}, 409 if exc.setup else 502)


@app.exception_handler(RequestValidationError)
async def invalid(_, exc: RequestValidationError):
    """One readable sentence, and the fields it is about."""
    fields = {}
    for error in exc.errors():
        name = ".".join(str(part) for part in error["loc"] if part != "body")
        text = error["msg"].removeprefix("Value error, ")
        fields[name] = text if error["type"] == "value_error" else "Nieprawidłowa wartość."
    detail = fields.get("") or "Popraw zaznaczone pola."
    return JSONResponse({"detail": detail, "fields": fields}, 422)


@app.get("/api/health")
def health():
    with transaction() as conn:
        conn.execute("SELECT 1")
    return {"ok": True}


@app.get("/api/status")
def status():
    with transaction() as conn:
        worker = conn.execute(
            "SELECT seen > now() - interval '30 seconds' AS alive FROM worker"
        ).fetchone()
        failed = conn.execute(
            """SELECT id, kind, error, finished FROM tasks WHERE state = 'failed'
            ORDER BY id DESC LIMIT 20"""
        ).fetchall()
    return {"worker": bool(worker and worker["alive"]), "failed": failed}


@app.post("/api/tasks/{task_id}/retry")
def retry(task_id: int):
    """Run a failed task again. Every task is safe to repeat."""
    with transaction() as conn:
        row = conn.execute(
            "DELETE FROM tasks WHERE id = %s AND state = 'failed' RETURNING *", (task_id,)
        ).fetchone()
        if not row or row["kind"] not in KINDS:
            raise NotFound("Nie ma takiego zadania.")
        enqueue(conn, row["kind"], row["payload"], key=row["key"], priority=row["priority"])
    return {"ok": True}
