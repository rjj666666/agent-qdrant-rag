import redis
from config.settings import settings
from utils.logger import logger

r = redis.from_url(settings.REDIS_URL)

def get_lock_key(username: str) -> str:
    return f"login:fail:{username}"

def incr_login_fail(username: str):
    """登录失败计数 +1，自动设置过期时间"""
    key = get_lock_key(username)
    cnt = r.incr(key)
    if cnt == 1:
        r.expire(key, settings.LOGIN_FAIL_LOCK_SECONDS)
    return cnt

def get_login_fail_count(username: str) -> int:
    v = r.get(get_lock_key(username))
    return int(v) if v else 0

def clear_login_fail(username: str):
    """登录成功，清空失败计数"""
    r.delete(get_lock_key(username))

def is_user_locked(username: str) -> bool:
    return get_login_fail_count(username) >= settings.LOGIN_FAIL_MAX
