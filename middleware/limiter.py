from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from fastapi import Request, HTTPException

redis_uri = "redis://127.0.0.1:6379/0"

def get_user_key(request: Request):
    if hasattr(request.state, "limiter_key"):
        return request.state.limiter_key
    return f"ip:{request.client.host}"

limiter = Limiter(key_func=get_user_key, storage_uri=redis_uri)

# 改成 async
async def rate_limit_exception_handler(request: Request, exc: RateLimitExceeded):
    raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
