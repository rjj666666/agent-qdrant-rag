from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from config.constants import KnowledgeType, DocAuditStatus


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=128, description="知识库名称")
    description: Optional[str] = Field(None, max_length=512, description="简介")


class KnowledgeBaseResponse(BaseModel):
    kb_id: str
    name: str
    description: Optional[str]
    knowledge_type: str
    team_id: Optional[str]
    visibility: str
    like_count: int
    collect_count: int
    create_time: str

    class Config:
        from_attributes = True


# 文档上传【表单之外的业务参数】
class DocumentUploadMeta(BaseModel):
    knowledge_type: KnowledgeType = Field(..., description="personal 个人库 / team 团队库")
    kb_id: str = Field(..., description="知识库ID，个人/团队都要传")
    team_id: str | None = Field(default=None, description="团队库必填；个人库传 null")


# 文档审核（管理员审核待入库文档）
class DocAuditAction(BaseModel):
    doc_id: str = Field(..., description="待审核文档ID")
    pass_flag: bool = Field(..., description="True 通过，False 驳回")
    audit_comment: str = Field(default="", description="审核备注、驳回理由")


# 返回单条文档详情
class DocumentInfo(BaseModel):
    doc_id: str
    knowledge_type: KnowledgeType
    kb_id: str
    team_id: str | None
    owner_user_id: str
    file_name: str
    file_type: str
    file_path: str
    chunk_count: int | None
    doc_audit_status: DocAuditStatus
    auditor_user_id: str | None
    doc_audit_comment: str | None
    doc_audited_at: datetime | None

    vector_sync_status: str
    vector_sync_msg: str | None
    vector_synced_at: datetime | None

    create_time: datetime

    class Config:
        from_attributes = True


class DocumentUploadResponse(BaseModel):
    ok: bool
    msg: str
    doc: DocumentInfo | None = None


class DocumentDelete(BaseModel):
    doc_id: str
    kb_id: str
    team_id: str | None = None
