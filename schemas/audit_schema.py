from pydantic import BaseModel, Field
from datetime import datetime
from config.constants import AuditStatus


class AuditRecordCreate(BaseModel):
    team_id: str
    ask_user_id: str
    question: str
    answer_draft: str
    retrieved_context: list | None = None


class AuditApprove(BaseModel):
    audit_id: str
    pass_flag: bool
    audit_comment: str = Field(default="", max_length=500)


class AuditRecordResponse(BaseModel):
    audit_id: str
    team_id: str
    ask_user_id: str
    auditor_user_id: str | None
    question: str
    answer_draft: str
    retrieved_context: str | None
    status: AuditStatus
    audit_comment: str | None
    created_at: datetime

    class Config:
        from_attributes = True
