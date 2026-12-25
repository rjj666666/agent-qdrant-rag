from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from typing import List
import uuid

from config.constants import UserRole
from db.base import get_db
from db.crud import (
    create_team_kb_with_audit,
    create_team,
    get_team_by_id,
    list_team_kb_pending,
    update_team,
    delete_team_soft,
    create_join_request,
    list_pending_join_request,
    approve_join_request,
    reject_join_request,
    cancel_join_request,
    create_team_invite,
    accept_invite,
    reject_invite,
    list_members_by_team,
    deactivate_membership,
    get_membership,
    is_team_admin,
    update_membership_role,
    add_team_auditor,
    remove_team_auditor,
    list_team_auditors,
    count_team_admin
)
from db.models import User
from middleware.auth_middleware import get_current_user
from middleware.limiter import limiter
from schemas.team_schema import (
    TeamAuditPolicyUpdate,
    TeamCreate,
    TeamKBAuditAction,
    TeamKBCreate,
    TeamKBResponse,
    TeamUpdate,
    TeamResponse,
    JoinRequestCreate,
    JoinRequestResponse,
    InviteCreate,
    InviteResponse,
    MembershipResponse,
    UpdateMemberRole,
    TeamAuditorAdd,
    TeamAuditorResponse
)
from utils.logger import logger

router = APIRouter(prefix="/team", tags=["team"])

MAX_TEAM_NAME = 64
MAX_REMARK = 256
MAX_AUDIT_SKIP_SUFFIX_LEN = 256


def is_valid_uuid_like(s: str) -> bool:
    try:
        uuid.UUID(s)
        return True
    except ValueError:
        return False


@router.post("/", response_model=TeamResponse)
@limiter.limit("20/minute")
def create_team_api(
    request: Request,
    req: TeamCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if len(req.team_name) > MAX_TEAM_NAME:
        raise HTTPException(status_code=400, detail="团队名称过长")

    # 可选：改成后端自动生成 team_id，取消前端传入
    # team_id = str(uuid.uuid4())
    if not is_valid_uuid_like(req.team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")

    if get_team_by_id(db, req.team_id):
        raise HTTPException(status_code=400, detail="team_id 已存在")

    team = create_team(
        db,
        team_id=req.team_id,
        team_name=req.team_name,
        creator_user_id=current_user.user_id
    )
    return team


@router.get("/{team_id}", response_model=TeamResponse)
@limiter.limit("120/minute")
def get_team(
    request: Request,
    team_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")

    team = get_team_by_id(db, team_id)
    if not team:
        raise HTTPException(status_code=404, detail="团队不存在")
    if not get_membership(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try view team {team_id} without membership")
        raise HTTPException(status_code=403, detail="非团队成员，不可查看该团队信息")
    return team


@router.patch("/{team_id}", response_model=TeamResponse)
@limiter.limit("60/minute")
def patch_team(
    request: Request,
    team_id: str,
    req: TeamUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")
    if req.team_name and len(req.team_name) > MAX_TEAM_NAME:
        raise HTTPException(status_code=400, detail="团队名称过长")

    if not is_team_admin(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try patch team {team_id}, not admin")
        raise HTTPException(status_code=403, detail="仅管理员可修改团队")

    team = update_team(
        db,
        team_id,
        team_name=req.team_name,
        status=req.status,
        allow_join_request=req.allow_join_request
    )
    if not team:
        raise HTTPException(status_code=404, detail="团队不存在")
    return team


@router.delete("/{team_id}")
@limiter.limit("20/minute")
def soft_del_team(
    request: Request,
    team_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")

    if not is_team_admin(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try delete team {team_id}, not admin")
        raise HTTPException(status_code=403, detail="仅管理员可删除团队")

    team = delete_team_soft(db, team_id, current_user.user_id)
    if not team:
        raise HTTPException(status_code=404, detail="团队不存在")
    return {"ok": True}


# ========= 加入申请 =========
@router.post("/join-request", response_model=JoinRequestResponse)
@limiter.limit("30/minute")
def submit_join_request(
    request: Request,
    req: JoinRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(req.team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")
    if req.remark and len(req.remark) > MAX_REMARK:
        raise HTTPException(status_code=400, detail="备注过长")

    try:
        return create_join_request(
            db,
            team_id=req.team_id,
            user_id=current_user.user_id,
            remark=req.remark
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{team_id}/join-request/pending", response_model=List[JoinRequestResponse])
@limiter.limit("60/minute")
def list_pending_req(
    request: Request,
    team_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")
    if not is_team_admin(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try list join request of {team_id}, not admin")
        raise HTTPException(status_code=403, detail="仅管理员查看待审批申请")
    return list_pending_join_request(db, team_id)


@router.post("/join-request/{request_id}/approve")
@limiter.limit("30/minute")
def approve_req(
    request: Request,
    request_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(request_id):
        raise HTTPException(status_code=400, detail="request_id 格式非法")
    try:
        return approve_join_request(db, request_id, reviewer_user_id=current_user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/join-request/{request_id}/reject")
@limiter.limit("30/minute")
def reject_req(
    request: Request,
    request_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(request_id):
        raise HTTPException(status_code=400, detail="request_id 格式非法")
    try:
        return reject_join_request(db, request_id, reviewer_user_id=current_user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/join-request/{request_id}/cancel")
@limiter.limit("30/minute")
def cancel_req(
    request: Request,
    request_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(request_id):
        raise HTTPException(status_code=400, detail="request_id 格式非法")
    try:
        return cancel_join_request(db, request_id, operator_user_id=current_user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ========= 管理员邀请 =========
@router.post("/invite", response_model=InviteResponse)
@limiter.limit("30/minute")
def create_invite(
    request: Request,
    req: InviteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(req.team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")
    if not is_valid_uuid_like(req.invitee_user_id):
        raise HTTPException(status_code=400, detail="被邀请用户 id 格式非法")
    if req.remark and len(req.remark) > MAX_REMARK:
        raise HTTPException(status_code=400, detail="备注过长")

    if req.role not in UserRole:
        raise HTTPException(status_code=400, detail="角色不合法")

    if not is_team_admin(db, req.team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try invite to team {req.team_id}, not admin")
        raise HTTPException(status_code=403, detail="仅团队管理员可以发送邀请")
    try:
        return create_team_invite(
            db,
            team_id=req.team_id,
            inviter_user_id=current_user.user_id,
            invitee_user_id=req.invitee_user_id,
            role=req.role,
            remark=req.remark
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/invite/{invite_id}/accept")
@limiter.limit("30/minute")
def accept_invite_api(
    request: Request,
    invite_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(invite_id):
        raise HTTPException(status_code=400, detail="invite_id 格式非法")
    try:
        return accept_invite(db, invite_id, operator_user_id=current_user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/invite/{invite_id}/reject")
@limiter.limit("30/minute")
def reject_invite_api(
    request: Request,
    invite_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(invite_id):
        raise HTTPException(status_code=400, detail="invite_id 格式非法")
    try:
        return reject_invite(db, invite_id, operator_user_id=current_user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ========= 成员管理 =========
@router.get("/{team_id}/members", response_model=List[MembershipResponse])
@limiter.limit("120/minute")
def list_members(
    request: Request,
    team_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")
    if not get_membership(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try list members of {team_id} without membership")
        raise HTTPException(status_code=403, detail="非团队成员不可查看成员列表")
    return list_members_by_team(db, team_id)


@router.patch("/{team_id}/members/{target_user_id}/role", response_model=MembershipResponse)
@limiter.limit("30/minute")
def patch_member_role(
    request: Request,
    team_id: str,
    target_user_id: str,
    req: UpdateMemberRole,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id) or not is_valid_uuid_like(target_user_id):
        raise HTTPException(status_code=400, detail="id 格式非法")

    if req.new_role not in UserRole:
        raise HTTPException(status_code=400, detail="角色不合法")

    if not is_team_admin(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try change role in {team_id}, not admin")
        raise HTTPException(status_code=403, detail="仅管理员可修改成员角色")

    mem = get_membership(db, team_id, target_user_id)
    if not mem:
        raise HTTPException(status_code=404, detail="该用户不是团队成员")

    if target_user_id == current_user.user_id and req.new_role != UserRole.TEAM_ADMIN:
        raise HTTPException(status_code=400, detail="不能将自己降级")

    if req.new_role != UserRole.TEAM_ADMIN:
        admin_count = count_team_admin(db, team_id)
        if admin_count <= 1:
            raise HTTPException(status_code=400, detail="团队至少保留一名管理员")

    try:
        return update_membership_role(db, team_id, target_user_id, req.new_role.value)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{team_id}/leave")
@limiter.limit("30/minute")
def leave_team(
    request: Request,
    team_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")

    admin_count = count_team_admin(db, team_id)
    if admin_count <= 1 and is_team_admin(db, team_id, current_user.user_id):
        raise HTTPException(status_code=400, detail="你是团队最后一名管理员，不能直接退出，请先移交管理员")
    try:
        deactivate_membership(db, team_id, current_user.user_id)
        return {"ok": True, "msg": "已退出团队"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{team_id}/remove-member/{target_user_id}")
@limiter.limit("30/minute")
def remove_member(
    request: Request,
    team_id: str,
    target_user_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id) or not is_valid_uuid_like(target_user_id):
        raise HTTPException(status_code=400, detail="id 格式非法")

    if not is_team_admin(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try remove member from {team_id}, not admin")
        raise HTTPException(status_code=403, detail="仅管理员可移除成员")

    if target_user_id == current_user.user_id:
        raise HTTPException(status_code=400, detail="不能移除自己，请使用退出团队接口")

    if is_team_admin(db, team_id, target_user_id):
        admin_count = count_team_admin(db, team_id)
        if admin_count <= 1:
            raise HTTPException(status_code=400, detail="团队至少保留一名管理员")
    try:
        deactivate_membership(db, team_id, target_user_id)
        return {"ok": True, "msg": "成员已移除"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ========= 团队审核人管理 =========
@router.post("/{team_id}/auditor", response_model=TeamAuditorResponse)
@limiter.limit("30/minute")
def add_auditor(
    request: Request,
    team_id: str,
    req: TeamAuditorAdd,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id) or not is_valid_uuid_like(req.user_id):
        raise HTTPException(status_code=400, detail="id 格式非法")
    if not is_team_admin(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try add auditor to {team_id}, not admin")
        raise HTTPException(status_code=403, detail="仅团队管理员可添加审核人")
    try:
        return add_team_auditor(db, team_id, req.user_id, operator_user_id=current_user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/{team_id}/auditor/{user_id}", response_model=TeamAuditorResponse)
@limiter.limit("30/minute")
def del_auditor(
    request: Request,
    team_id: str,
    user_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id) or not is_valid_uuid_like(user_id):
        raise HTTPException(status_code=400, detail="id 格式非法")
    if not is_team_admin(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try remove auditor from {team_id}, not admin")
        raise HTTPException(status_code=403, detail="仅团队管理员可移除审核人")
    try:
        return remove_team_auditor(db, team_id, user_id, operator_user_id=current_user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{team_id}/auditor", response_model=List[TeamAuditorResponse])
@limiter.limit("120/minute")
def get_auditor_list(
    request: Request,
    team_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")
    if not get_membership(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try view auditor list of {team_id} without membership")
        raise HTTPException(status_code=403, detail="非团队成员")
    return list_team_auditors(db, team_id)


# ========= 审批策略 =========
@router.patch("/{team_id}/policy/audit")
@limiter.limit("30/minute")
def update_team_audit_policy(
    request: Request,
    team_id: str,
    req: TeamAuditPolicyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")
    if not is_team_admin(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try update audit policy of {team_id}, not admin")
        raise HTTPException(status_code=403, detail="仅团队管理员可修改审批策略")

    team = get_team_by_id(db, team_id)
    if not team:
        raise HTTPException(status_code=404, detail="团队不存在")

    if req.audit_skip_suffix and len(req.audit_skip_suffix) > MAX_AUDIT_SKIP_SUFFIX_LEN:
        raise HTTPException(status_code=400, detail="跳过后缀配置过长")

    team.enable_team_doc_audit = req.enable_team_doc_audit
    team.enable_personal_doc_audit = req.enable_personal_doc_audit
    team.audit_skip_suffix = req.audit_skip_suffix
    db.commit()
    db.refresh(team)
    return team

# ========= 团队知识库（新建、待审列表、审批） =========
@router.post("/{team_id}/kb", response_model=TeamKBResponse)
@limiter.limit("30/minute")
def create_team_kb(
    request: Request,
    team_id: str,
    req: TeamKBCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")

    membership = get_membership(db, team_id, current_user.user_id)
    if not membership:
        logger.warning(f"user {current_user.user_id} try create team kb in {team_id}, not member")
        raise HTTPException(status_code=403, detail="非团队成员，不能创建团队知识库")

    admin = is_team_admin(db, team_id, current_user.user_id)
    kb = create_team_kb_with_audit(
        db=db,
        team_id=team_id,
        owner_user_id=current_user.user_id,
        name=req.name,
        description=req.description,
        is_admin=admin
    )
    return kb


@router.get("/{team_id}/kb/pending", response_model=list[TeamKBResponse])
@limiter.limit("60/minute")
def list_team_kb_pending_api(
    request: Request,
    team_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    if not is_valid_uuid_like(team_id):
        raise HTTPException(status_code=400, detail="team_id 格式非法")

    if not is_team_admin(db, team_id, current_user.user_id):
        logger.warning(f"user {current_user.user_id} try view pending kb of {team_id}, not admin")
        raise HTTPException(status_code=403, detail="仅团队管理员可查看待审核知识库")

    return list_team_kb_pending(db, team_id)



