import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.routers import auth, chat, commerce
from app.database import init_db
from app.mcp_server.server import current_mcp_token, mcp
from app.routers import auth, commerce
from app.seed import seed_database
from app.services.simulator import run_order_simulator


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_database()
    sim_task = asyncio.create_task(run_order_simulator(interval_seconds=15))
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        sim_task.cancel()


app = FastAPI(title="Twiggy Genie API & MCP Server", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def mcp_bearer_middleware(request: Request, call_next):
    if request.url.path.startswith("/mcp"):
        auth_header = request.headers.get("authorization", "")
        if not auth_header.lower().startswith("bearer "):
            return JSONResponse(status_code=401, content={"detail": "Missing Bearer token for /mcp."})
        token_value = auth_header.split(" ", 1)[1].strip()
        ctx_token = current_mcp_token.set(token_value)
        try:
            return await call_next(request)
        finally:
            current_mcp_token.reset(ctx_token)
    return await call_next(request)


app.include_router(auth.router)
app.include_router(commerce.router)
app.include_router(chat.router)
app.mount("/mcp", mcp.streamable_http_app())


@app.get("/health")
def health():
    return {"status": "ok", "service": "twiggy-genie"}