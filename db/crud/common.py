from __future__ import annotations
import json
import re
from datetime import datetime
from sqlalchemy.orm import Session
from config.constants import (
    AuditStatus, DocAuditStatus, KnowledgeType, TeamStatus, UserRole,
    JoinRequestStatus, InviteStatus
)
from db.models import TeamOperationLog
from utils.logger import logger
from utils.pwd import get_password_hash, verify_password

TEAM_STATUS = {e.value for e in TeamStatus}
USER_ROLE = {e.value for e in UserRole}
AUDIT_STATUS = {e.value for e in AuditStatus}
JOIN_REQ_STATUS = {e.value for e in JoinRequestStatus}
INVITE_STATUS = {e.value for e in InviteStatus}

def log_team_operation(
    db: Session,
    team_id: str,
    operator_user_id: str,
    action: str,
    target_user_id: str | None = None,
    before: dict | None = None,
    after: dict | None = None,
    remark: str | None = None
):
    log = TeamOperationLog(
        team_id=team_id,
        operator_user_id=operator_user_id,
        target_user_id=target_user_id,
        action=action,
        before_value=json.dumps(before, ensure_ascii=False) if before else None,
        after_value=json.dumps(after, ensure_ascii=False) if after else None,
        remark=remark
    )
    db.add(log)

def _validate_password_complexity(pwd: str):
    if not re.search(r"[a-z]", pwd):
        raise ValueError("密码必须包含小写英文字母")
    if not re.search(r"[A-Z]", pwd):
        raise ValueError("密码必须包含大写英文字母")
    if not re.search(r"[0-9]", pwd):
        raise ValueError("密码必须包含数字")
