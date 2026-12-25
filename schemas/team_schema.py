from pydantic import BaseModel, Field
from config.constants import UserRole, JoinRequestStatus, InviteStatus, TeamStatus
from datetime import datetime


class TeamCreate(BaseModel):
    team_id: str = Field(..., min_length=2, max_length=64)
    team_name: str = Field(..., min_length=2, max_length=128)


class TeamUpdate(BaseModel):
    team_name: str | None = Field(None, min_length=2, max_length=128)
    status: TeamStatus | None = None
    allow_join_request: bool | None = None


# 原有 TeamResponse 补上策略字段
class TeamResponse(BaseModel):
    team_id: str
    team_name: str
    status: str
    allow_join_request: bool
    is_deleted: bool

    enable_team_doc_audit: bool
    enable_personal_doc_audit: bool
    audit_skip_suffix: str

    class Config:
        from_attributes = True


# 新增审批策略更新入参
class TeamAuditPolicyUpdate(BaseModel):
    enable_team_doc_audit: bool
    enable_personal_doc_audit: bool
    audit_skip_suffix: str


# ========== 团队审核人相关 ==========
class TeamAuditorAdd(BaseModel):
    user_id: str


class TeamAuditorResponse(BaseModel):
    id: str
    team_id: str
    user_id: str
    is_active: bool

    class Config:
        from_attributes = True


# 申请加入
class JoinRequestCreate(BaseModel):
    team_id: str
    remark: str | None = None


class JoinRequestReview(BaseModel):
    request_id: str
    comment: str | None = None


class JoinRequestResponse(BaseModel):
    request_id: str
    team_id: str
    user_id: str
    status: JoinRequestStatus
    remark: str | None
    requested_at: datetime
    reviewed_at: datetime | None
    reviewer_user_id: str | None
    review_comment: str | None

    class Config:
        from_attributes = True


# 管理员邀请
class InviteCreate(BaseModel):
    team_id: str
    invitee_user_id: str
    role: UserRole = UserRole.USER
    remark: str | None = None


class InviteResponse(BaseModel):
    invite_id: str
    team_id: str
    inviter_user_id: str
    invitee_user_id: str
    role: UserRole
    remark: str | None
    status: InviteStatus
    invited_at: datetime
    acted_at: datetime | None

    class Config:
        from_attributes = True


# 成员、角色修改
class MembershipResponse(BaseModel):
    team_id: str
    user_id: str
    role: UserRole
    is_active: bool
    joined_at: datetime

    class Config:
        from_attributes = True


class UpdateMemberRole(BaseModel):
    new_role: UserRole = Field(..., description="成员新角色")

# ========== 团队知识库审批 ==========
class TeamKBCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: str | None = Field(None, max_length=512)


class TeamKBAuditAction(BaseModel):
    pass_flag: bool


class TeamKBResponse(BaseModel):
    kb_id: str
    name: str
    description: str | None
    knowledge_type: str
    team_id: str | None
    owner_user_id: str
    kb_audit_status: str
    visibility: str
    like_count: int
    collect_count: int
    create_time: datetime

    class Config:
        from_attributes = True

# ========== 知识库修改、合并、撤销合并 ==========
class KBUpdateName(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)

class KBUpdateVisibility(BaseModel):
    visibility: str = Field(..., pattern="^(private|public)$")

class KBMerge(BaseModel):
    source_kb_id: str
    target_kb_id: str

class KBUndoMerge(BaseModel):
    kb_id: str  # 被合并的 source_kb_id


