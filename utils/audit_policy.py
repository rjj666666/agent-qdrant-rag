from pathlib import Path
from config.constants import DocAuditStatus, KnowledgeType

def resolve_doc_audit_status(
    knowledge_type: KnowledgeType,
    file_name: str,
    team_enable_team_doc_audit: bool,
    team_enable_personal_doc_audit: bool,
    audit_skip_suffix: str
) -> DocAuditStatus:
    """
    根据团队策略 + 文件类型，算出文档初始审核状态
    返回：PENDING / PASS
    """
    # 白名单免审批
    if audit_skip_suffix:
        suffix_list = [s.strip().lower() for s in audit_skip_suffix.split(",") if s.strip()]
        ext = Path(file_name).suffix.lstrip(".").lower()
        if ext in suffix_list:
            return DocAuditStatus.PASS

    if knowledge_type == KnowledgeType.TEAM:
        if team_enable_team_doc_audit:
            return DocAuditStatus.PENDING
        return DocAuditStatus.PASS
    else:
        if team_enable_personal_doc_audit:
            return DocAuditStatus.PENDING
        return DocAuditStatus.PASS
