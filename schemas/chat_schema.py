from pydantic import BaseModel, Field, model_validator
from typing import Optional

class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1)
    session_id: Optional[str] = None
    team_id: Optional[str] = None
    kb_id: Optional[str] = None
    doc_id: Optional[str] = None   # 新增

    @model_validator(mode="after")
    def require_one_source(self):
        if not self.kb_id and not self.team_id:
            raise ValueError("必须提供 kb_id 或者 team_id 其中之一")
        # 额外约束：doc_id 只能搭配 kb_id，不能单独/搭配 team_id
        if self.doc_id and not self.kb_id:
            raise ValueError("指定 doc_id 时必须同时传入 kb_id")
        return self

class ChatResponse(BaseModel):
    ok: bool
    msg: str
    audit_id: str | None = None
    draft: str | None = None
    retrieval_context: list = []
    status: str | None = None
    final_answer: str | None = None
