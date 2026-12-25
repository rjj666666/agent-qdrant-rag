from pathlib import Path
from sqlalchemy import (
    Integer, create_engine, Column, String, Text, DateTime, Index, Boolean, UniqueConstraint
)
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from datetime import datetime
import uuid

from config.constants import (
    AuditStatus, DocAuditStatus, KnowledgeType, TeamStatus,
    JoinRequestStatus, UserRole
)

SQLALCHEMY_DATABASE_URL = "sqlite:///./agent.db"
db_path = Path(SQLALCHEMY_DATABASE_URL.removeprefix("sqlite:///")).resolve()
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """基础Model，统一注入创建时间、更新时间"""
    create_time = Column(DateTime, default=datetime.utcnow, comment="创建时间(UTC)")
    update_time = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, comment="最后更新时间(UTC)")


class Team(Base):
    """团队表"""
    __tablename__ = "team"

    team_id = Column(String(64), primary_key=True, index=True, comment="团队唯一ID")
    team_name = Column(String(128), nullable=False, comment="团队名称")
    status = Column(String(32), default=TeamStatus.ENABLE, comment="状态：enable启用 / disable禁用")
    allow_join_request = Column(Boolean, default=True, comment="是否允许用户提交加入申请")
    is_deleted = Column(Boolean, default=False, comment="软删除标记")

    # 审批策略配置
    enable_team_doc_audit = Column(Boolean, default=True, comment="团队文档是否开启审批")
    enable_personal_doc_audit = Column(Boolean, default=False, comment="个人文档是否开启审批")
    audit_skip_suffix = Column(Text, default="", comment="跳过审批后缀，逗号分隔：pdf,txt,md")


class User(Base):
    """用户账号本体：账号、密码，不再绑定单一团队、全局角色"""
    __tablename__ = "user"

    user_id = Column(String(64), primary_key=True, index=True, comment="用户唯一ID")
    username = Column(String(64), nullable=False, unique=True, comment="用户名")
    password_hash = Column(String(256), nullable=False, comment="密码哈希，不存明文")
    is_deleted = Column(Boolean, default=False, comment="软删除标记")


class TeamMembership(Base):
    """用户-团队多对多成员关系，角色在这里定义，一个用户可以属于多个团队"""
    __tablename__ = "team_membership"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    team_id = Column(String(64), index=True, nullable=False)
    user_id = Column(String(64), index=True, nullable=False)
    role = Column(String(32), nullable=False, default=UserRole.USER)
    is_active = Column(Boolean, default=True, comment="False 代表已退出/被移除，保留历史")
    joined_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("idx_membership_team_user", "team_id", "user_id"),
        UniqueConstraint("team_id", "user_id", name="uq_team_user_membership"),
    )


class TeamAuditor(Base):
    """团队专属审核人名单：只有名单内的人可以审核该团队文档/回答草稿"""
    __tablename__ = "team_auditor"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    team_id = Column(String(64), index=True, nullable=False)
    user_id = Column(String(64), index=True, nullable=False)
    is_active = Column(Boolean, default=True, comment="是否有效")
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("idx_team_auditor_team", "team_id"),
        Index("idx_team_auditor_user", "user_id"),
        UniqueConstraint("team_id", "user_id", name="uq_team_auditor_team_user"),
    )


class TeamJoinRequest(Base):
    """用户主动申请加入团队申请表"""
    __tablename__ = "team_join_request"

    request_id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    team_id = Column(String(64), index=True, nullable=False)
    user_id = Column(String(64), index=True, nullable=False)
    status = Column(String(32), nullable=False, default=JoinRequestStatus.PENDING)
    remark = Column(Text, nullable=True)
    requested_at = Column(DateTime, default=datetime.utcnow)
    reviewed_at = Column(DateTime, nullable=True)
    reviewer_user_id = Column(String(64), nullable=True)
    review_comment = Column(Text, nullable=True)
    expired_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_join_req_team_status", "team_id", "status"),
        Index("idx_join_req_user", "user_id"),
    )


class TeamInvite(Base):
    """管理员主动邀请表，独立于用户主动申请"""
    __tablename__ = "team_invite"

    invite_id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    team_id = Column(String(64), index=True, nullable=False)
    invitee_user_id = Column(String(64), index=True, nullable=False, comment="被邀请人")
    inviter_user_id = Column(String(64), index=True, nullable=False, comment="发起邀请的管理员")
    role = Column(String(32), nullable=False, default=UserRole.USER, comment="邀请时预设角色")
    remark = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="pending")
    invited_at = Column(DateTime, default=datetime.utcnow)
    acted_at = Column(DateTime, nullable=True)
    expired_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_invite_team_status", "team_id", "status"),
        Index("idx_invite_invitee", "invitee_user_id"),
    )


class AuditRecord(Base):
    """后置回答审核台账表（对话回答草稿审核）"""
    __tablename__ = "audit_record"

    audit_id = Column(String(64), primary_key=True, index=True, comment="审计记录唯一ID")
    team_id = Column(String(64), index=True, nullable=False, comment="所属团队ID")
    ask_user_id = Column(String(64), index=True, nullable=False, comment="提问用户ID")
    question = Column(Text, nullable=False, comment="用户原始提问")
    answer_draft = Column(Text, nullable=False, comment="待审核回答草稿")
    retrieval_context = Column(Text, nullable=True, comment="本次RAG检索到的引用片段，JSON字符串")
    status = Column(String(32), default=AuditStatus.PENDING, comment="审核状态：pending待审核 / pass通过 / reject驳回")
    auditor_user_id = Column(String(64), nullable=True, comment="审核人用户ID")
    audit_comment = Column(Text, nullable=True, comment="审核备注/驳回理由")
    audited_at = Column(DateTime, nullable=True, comment="审核发生时间(UTC)")

    __table_args__ = (
        Index("idx_audit_team_status", "team_id", "status"),
        Index("idx_audit_team_ctime", "team_id", "create_time"),
    )


class Document(Base):
    """文档表：团队文档 + 个人私有文档统一在这里"""
    __tablename__ = "document"

    doc_id = Column(String(64), primary_key=True, index=True, comment="文档ID")
    knowledge_type = Column(String(32), nullable=False, default=KnowledgeType.TEAM,
                            comment="知识库类型: team 团队库 / personal 个人私有库")
    team_id = Column(String(64), index=True, nullable=True, comment="团队库填team_id；个人库为null")
    owner_user_id = Column(String(64), index=True, nullable=False, comment="文档归属上传者")
    kb_id = Column(String(64), index=True, nullable=False, comment="所属知识库 ID，绑定 KnowledgeBase.kb_id")
    file_name = Column(String(256), nullable=False, comment="原始文件名")
    file_type = Column(String(32), nullable=False, comment="文件类型 pdf/txt/docx")
    file_path = Column(String(512), nullable=False, comment="本地存储路径")
    file_md5 = Column(String(64), nullable=False, index=True)
    chunk_count = Column(Integer, nullable=True, comment="分片数量")

    # 文档内容审核（合规审核）
    doc_audit_status = Column(String(32), nullable=False, default=DocAuditStatus.PENDING,
                              comment="文档审核状态：pending / pass / reject")
    auditor_user_id = Column(String(64), nullable=True, comment="文档审核人")
    doc_audit_comment = Column(Text, nullable=True, comment="文档审核备注")
    doc_audited_at = Column(DateTime, nullable=True, comment="文档审核时间")

    # 向量库同步状态
    vector_sync_status = Column(String(32), nullable=False, default="pending",
                                comment="向量同步：pending待向量化 / success成功 / failed失败")
    vector_sync_msg = Column(Text, nullable=True, comment="向量化失败原因")
    vector_synced_at = Column(DateTime, nullable=True, comment="向量入库时间")

        # 向量清理异步任务状态（软删除后清理 qdrant）
    vector_clean_task_id = Column(String(64), nullable=True, comment="向量清理 celery task id")
    vector_clean_status = Column(String(32), nullable=False, default="pending",
                                 comment="向量清理：pending排队 / done完成 / failed失败")
    vector_clean_msg = Column(Text, nullable=True, comment="向量清理失败原因")


    is_deleted = Column(Boolean, default=False, comment="软删除标记")

    __table_args__ = (
        Index("idx_doc_team", "team_id"),
        Index("idx_doc_owner", "owner_user_id"),
        Index("idx_doc_kb","kb_id"),
        Index("idx_doc_type_status", "knowledge_type", "doc_audit_status"),
        Index("idx_doc_vector_sync", "vector_sync_status"),
        Index("idx_doc_vector_clean", "vector_clean_status"),
    )

class KnowledgeBase(Base):
    """知识库（逻辑容器）：个人库 / 团队库，控制公开、广场展示"""
    __tablename__ = "knowledge_base"

    kb_id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()), index=True)
    name = Column(String(128), nullable=False, comment="知识库名称")
    description = Column(Text, nullable=True, comment="简介，广场展示用")
    knowledge_type = Column(String(32), nullable=False, comment="personal / team")
    team_id = Column(String(64), index=True, nullable=True, comment="团队库填 team_id，个人库 null")
    owner_user_id = Column(String(64), index=True, nullable=False, comment="创建者")

    # 新增：团队知识库审核状态
    kb_audit_status = Column(String(32), default="pass", comment="团队库审核：pending / pass / reject；个人库固定 pass")

    # 广场可见性
    visibility = Column(String(32), default="private", comment="private 隐藏 / public 广场可见")
    like_count = Column(Integer, default=0, comment="点赞数")
    collect_count = Column(Integer, default=0, comment="收藏数")

    # 合并标记
    merged_into_kb_id = Column(String(64), nullable=True, comment="合并到哪个知识库，非空代表已合并")
    merged_at = Column(DateTime, nullable=True)

    is_deleted = Column(Boolean, default=False)

    __table_args__ = (
        Index("idx_kb_owner", "owner_user_id"),
        Index("idx_kb_team", "team_id"),
        Index("idx_kb_type_vis", "knowledge_type", "visibility"),
        Index("idx_kb_audit", "kb_audit_status"),
    )


class KBAuditLog(Base):
    """知识库审核日志"""
    __tablename__ = "kb_audit_log"

    log_id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    kb_id = Column(String(64), index=True, nullable=False)
    auditor_user_id = Column(String(64), nullable=False)
    pass_flag = Column(Boolean, nullable=False)
    audit_comment = Column(Text, nullable=True)
    audit_time = Column(DateTime, nullable=False)

    __table_args__ = (
        Index("idx_kb_audit_log_kb", "kb_id"),
    )


class KBLike(Base):
    """知识库点赞，一个用户对一个库只能点一次"""
    __tablename__ = "kb_like"
    __table_args__ = (
        UniqueConstraint("kb_id", "user_id", name="uq_kb_like"),
        Index("idx_kb_like_kb", "kb_id"),
        Index("idx_kb_like_user", "user_id"),
    )
    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    kb_id = Column(String(64), nullable=False)
    user_id = Column(String(64), nullable=False)


class KBCollect(Base):
    """知识库收藏，一个用户对一个库只能收藏一次"""
    __tablename__ = "kb_collect"
    __table_args__ = (
        UniqueConstraint("kb_id", "user_id", name="uq_kb_collect"),
        Index("idx_kb_collect_kb", "kb_id"),
        Index("idx_kb_collect_user", "user_id"),
    )
    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    kb_id = Column(String(64), nullable=False)
    user_id = Column(String(64), nullable=False)


class KBMergeSnapshot(Base):
    """知识库合并快照：记录某次合并迁移了哪些文档，撤销合并时精准回滚"""
    __tablename__ = "kb_merge_snapshot"

    snapshot_id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_kb_id = Column(String(64), index=True, nullable=False, comment="被合并的源知识库")
    target_kb_id = Column(String(64), index=True, nullable=False, comment="合并到的目标知识库")
    doc_ids_json = Column(Text, nullable=False, comment="本次迁移的文档id数组，json")
    merged_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("idx_kb_merge_source", "source_kb_id"),
        Index("idx_kb_merge_target", "target_kb_id"),
    )



class DocAuditLog(Base):
    """文档审核独立日志，和回答审核 AuditRecord 分开，用于合规导出"""
    __tablename__ = "doc_audit_log"

    log_id = Column(String(64), primary_key=True, index=True, comment="日志ID")
    doc_id = Column(String(64), index=True, nullable=False, comment="被审核文档ID")
    team_id = Column(String(64), index=True, nullable=True, comment="团队ID，个人库可为空")
    knowledge_type = Column(String(32), nullable=False, comment="team / personal")
    owner_user_id = Column(String(64), index=True, nullable=False, comment="文档上传人")
    auditor_user_id = Column(String(64), nullable=False, comment="审核人")
    action = Column(String(32), nullable=False, comment="pass / reject")
    comment = Column(Text, nullable=True, comment="审核备注")

    __table_args__ = (
        Index("idx_doc_audit_doc", "doc_id"),
        Index("idx_doc_audit_team", "team_id"),
    )


class ChatSession(Base):
    """对话会话表"""
    __tablename__ = "chat_session"

    session_id = Column(String(64), primary_key=True, index=True, comment="会话唯一ID")
    team_id = Column(String(64), index=True, nullable=True, comment="团队对话可为team_id；个人知识库对话可为null")
    ask_user_id = Column(String(64), index=True, nullable=False, comment="提问用户ID")
    title = Column(String(256), default="新对话", comment="对话标题，前端展示")
    messages = Column(Text, nullable=False, comment="JSON序列化消息列表")
    is_deleted = Column(Boolean, default=False, comment="软删除标记")

    __table_args__ = (
        Index("idx_chat_team_user", "team_id", "ask_user_id"),
    )


class TeamOperationLog(Base):
    """团队成员、申请、邀请、权限变更操作审计日志，用于合规追溯"""
    __tablename__ = "team_operation_log"

    log_id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()), comment="日志唯一ID")
    team_id = Column(String(64), index=True, nullable=False, comment="所属团队ID")
    operator_user_id = Column(String(64), index=True, nullable=False, comment="操作执行人")
    target_user_id = Column(String(64), index=True, nullable=True, comment="被操作目标用户，退出时可为空")
    action = Column(String(48), nullable=False, comment="操作类型：approve_join / reject_join / invite / accept_invite / reject_invite / remove_member / change_role / leave_team / team_enable / team_disable")
    before_value = Column(Text, nullable=True, comment="变更前内容，JSON")
    after_value = Column(Text, nullable=True, comment="变更后内容，JSON")
    remark = Column(Text, nullable=True, comment="备注说明")

    __table_args__ = (
        Index("idx_team_op_team", "team_id"),
        Index("idx_team_op_operator", "operator_user_id"),
        Index("idx_team_op_target", "target_user_id"),
        Index("idx_team_op_action", "action"),
    )


def create_tables():
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


if __name__ == "__main__":
    create_tables()
    print("✅ 数据库表创建完成：agent.db")
