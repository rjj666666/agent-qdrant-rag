from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from middleware.limiter import limiter, rate_limit_exception_handler
from utils.logger import logger
import time

app = FastAPI(
    title="KeeperRAG MVP Phase1 API",
    version="0.1",
)

# ✅ CORS 放到最前面！
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exception_handler)

# 请求日志中间件
@app.middleware("http")
async def log_request_middleware(request: Request, call_next):
    start = time.time()
    user_id = None
    try:
        if hasattr(request.state, "current_user"):
            user_id = request.state.current_user.user_id
    except Exception:
        pass

    response = await call_next(request)
    duration = round((time.time() - start) * 1000, 2)
    client_ip = request.client.host if request.client else "unknown"

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    logger.info(
        "http_request",
        extra={
            "method": request.method,
            "path": request.url.path,
            "user_id": user_id,
            "status_code": response.status_code,
            "duration_ms": duration,
            "ip": client_ip,
        },
    )
    return response

# ✅ 全局异常使用 JSONResponse
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled server error")
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "msg": "服务器内部异常",
            "error": None
        }
    )

@app.get("/health")
def health_check():
    return {"ok": True, "status": "running"}

# 路由导入
from api.routes.auth import router as auth_router
from api.routes.team import router as team_router
from api.routes.knowledge_personal import router as knowledge_personal_router
from api.routes.audit import router as audit_router
from api.routes.session import router as session_router
from api.routes.chat import router as chat_router
from api.routes.user import router as user_router
from api.routes.doc_audit import router as doc_audit_router
from api.routes.knowledge_retry import router as knowledge_retry_router
from api.routes.knowledge_base import router as kb_router
from api.routes.kb_audit import router as kb_audit_router
from api.routes.kb_plaza import router as kb_plaza_router
from api.routes.accessible import router as accessible_router



app.include_router(auth_router)
app.include_router(team_router)
app.include_router(knowledge_personal_router)
app.include_router(audit_router)
app.include_router(session_router)
app.include_router(chat_router)
app.include_router(user_router)
app.include_router(doc_audit_router)
app.include_router(knowledge_retry_router)
app.include_router(kb_router)
app.include_router(kb_audit_router)
app.include_router(kb_plaza_router)
app.include_router(accessible_router)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False
    )
