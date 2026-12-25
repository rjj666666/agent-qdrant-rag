from enum import Enum

class UserRole(str, Enum):
    USER = "user"
    AUDITOR = "auditor"
    TEAM_ADMIN = "team_admin"

class AuditStatus(str, Enum):
    """回答草稿审核状态（对话审核）"""
    PENDING = "pending"
    PASS = "pass"
    REJECT = "reject"

class DocAuditStatus(str, Enum):
    """文档入库审核状态"""
    PENDING = "pending"
    PASS = "pass"
    REJECT = "reject"

class KnowledgeType(str, Enum):
    """知识库类型"""
    TEAM = "team"
    PERSONAL = "personal"

class TeamStatus(str, Enum):
    ENABLE = "enable"
    DISABLE = "disable"

class JoinRequestStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    EXPIRED = "expired"

class InviteStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EXPIRED = "expired"

class KbVisibility(str, Enum):
    PRIVATE = "private"
    PUBLIC = "public"

class KBAuditStatus(str, Enum):
    PENDING = "pending"
    PASS = "pass"
    REJECT = "reject"


# 文件白名单
ALLOW_FILE_EXT = {"pdf", "txt", "docx"}
MAX_UPLOAD_MB = 50
