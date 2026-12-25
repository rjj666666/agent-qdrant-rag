from __future__ import annotations
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_
from datetime import datetime
from config.constants import (
    TeamStatus, UserRole, JoinRequestStatus, InviteStatus
)
from db.models import (
    Team, TeamMembership, TeamAuditor, TeamJoinRequest, TeamInvite
)
from db.crud.common import TEAM_STATUS, USER_ROLE, log_team_operation
from utils.logger import logger

def create_team(db: Session, team_id: str, team_name: str, status: str = TeamStatus.ENABLE, creator_user_id: str = None) -> Team:
    if status not in TEAM_STATUS:
        raise ValueError(f"team status 只能是 {TEAM_STATUS}")
    db_team = Team(
        team_id=team_id,
        team_name=team_name,
        status=status,
        allow_join_request=True,
        is_deleted=False
    )
    db.add(db_team)
    db.flush()

    if creator_user_id:
        create_membership(db, team_id, creator_user_id, UserRole.TEAM_ADMIN, operator_user_id=creator_user_id)
        log_team_operation(
            db,
            team_id=team_id,
            operator_user_id=creator_user_id,
            action="team_create",
            after={"team_name": team_name, "status": status}
        )
    db.commit()
    db.refresh(db_team)
    logger.info(f"create team {team_id}")
    return db_team

def get_team_by_id(db: Session, team_id: str) -> Team | None:
    return db.query(Team).filter(and_(Team.team_id == team_id, Team.is_deleted == False)).first()

def update_team(db: Session, team_id: str, operator_user_id: str, team_name: str = None, status: str = None, allow_join_request: bool = None):
    team = get_team_by_id(db, team_id)
    if not team:
        return None
    before = {
        "team_name": team.team_name,
        "status": team.status,
        "allow_join_request": team.allow_join_request
    }
    if team_name is not None:
        team.team_name = team_name
    if status is not None:
        if status not in TEAM_STATUS:
            raise ValueError(f"team status 只能是 {TEAM_STATUS}")
        team.status = status
    if allow_join_request is not None:
        team.allow_join_request = allow_join_request
    after = {
        "team_name": team.team_name,
        "status": team.status,
        "allow_join_request": team.allow_join_request
    }
    log_team_operation(
        db,
        team_id=team_id,
        operator_user_id=operator_user_id,
        action="team_update",
        before=before,
        after=after
    )
    db.commit()
    db.refresh(team)
    logger.info(f"update team {team_id}")
    return team

def delete_team_soft(db: Session, team_id: str, operator_user_id: str):
    team = get_team_by_id(db, team_id)
    if not team:
        return None
    before = {"is_deleted": team.is_deleted}
    team.is_deleted = True
    after = {"is_deleted": True}
    log_team_operation(
        db,
        team_id=team_id,
        operator_user_id=operator_user_id,
        action="team_soft_delete",
        before=before,
        after=after
    )
    db.commit()
    logger.info(f"soft delete team {team_id}")
    return team

def create_membership(db: Session, team_id: str, user_id: str, role: UserRole = UserRole.USER, operator_user_id: str | None = None) -> TeamMembership:
    exist = db.query(TeamMembership).filter(
        and_(TeamMembership.team_id == team_id, TeamMembership.user_id == user_id, TeamMembership.is_active == True)
    ).first()
    if exist:
        raise ValueError("该用户已经是团队活跃成员")
    mem = TeamMembership(
        team_id=team_id,
        user_id=user_id,
        role=role.value,
        is_active=True,
        joined_at=datetime.utcnow()
    )
    db.add(mem)
    db.flush()
    if operator_user_id:
        log_team_operation(
            db,
            team_id=team_id,
            operator_user_id=operator_user_id,
            action="add_member",
            target_user_id=user_id,
            after={"role": role.value}
        )
    db.commit()
    db.refresh(mem)
    logger.info(f"membership created: team={team_id}, user={user_id}, role={role}")
    return mem

def get_membership(db: Session, team_id: str, user_id: str) -> TeamMembership | None:
    return db.query(TeamMembership).filter(
        and_(TeamMembership.team_id == team_id, TeamMembership.user_id == user_id, TeamMembership.is_active == True)
    ).first()

def list_members_by_team(db: Session, team_id: str):
    return db.query(TeamMembership).filter(
        and_(TeamMembership.team_id == team_id, TeamMembership.is_active == True)
    ).all()

def is_team_admin(db: Session, team_id: str, user_id: str) -> bool:
    m = get_membership(db, team_id, user_id)
    return m is not None and m.role == UserRole.TEAM_ADMIN.value

def count_team_admin(db: Session, team_id: str) -> int:
    return db.query(TeamMembership).filter(
        and_(TeamMembership.team_id == team_id,
             TeamMembership.is_active == True,
             TeamMembership.role == UserRole.TEAM_ADMIN.value)
    ).count()

def deactivate_membership(db: Session, team_id: str, user_id: str, operator_user_id: str):
    mem = get_membership(db, team_id, user_id)
    if not mem:
        raise ValueError("用户不是该团队活跃成员")
    before = {"is_active": mem.is_active, "role": mem.role}
    mem.is_active = False
    after = {"is_active": False}
    log_team_operation(
        db,
        team_id=team_id,
        operator_user_id=operator_user_id,
        action="remove_member" if operator_user_id != user_id else "leave_team",
        target_user_id=user_id,
        before=before,
        after=after
    )
    db.commit()
    db.refresh(mem)
    logger.info(f"membership deactivated team={team_id}, user={user_id}")
    return mem

def update_membership_role(db: Session, team_id: str, user_id: str, role_str: str, operator_user_id: str) -> TeamMembership:
    if role_str not in USER_ROLE:
        raise ValueError(f"非法角色，可选：{USER_ROLE}")
    mem = get_membership(db, team_id, user_id)
    if not mem:
        raise ValueError("该用户不是团队活跃成员")
    before = {"role": mem.role}
    mem.role = role_str
    after = {"role": role_str}
    log_team_operation(
        db,
        team_id=team_id,
        operator_user_id=operator_user_id,
        action="change_role",
        target_user_id=user_id,
        before=before,
        after=after
    )
    db.commit()
    db.refresh(mem)
    logger.info(f"update membership role team={team_id}, user={user_id}, role={role_str}")
    return mem

def list_user_teams(db: Session, user_id: str):
    return db.query(TeamMembership, Team).join(
        Team, TeamMembership.team_id == Team.team_id
    ).filter(
        TeamMembership.user_id == user_id,
        TeamMembership.is_active == True,
        Team.is_deleted == False
    ).all()

def add_team_auditor(db: Session, team_id: str, user_id: str, operator_user_id: str):
    exist = db.query(TeamAuditor).filter(
        TeamAuditor.team_id == team_id,
        TeamAuditor.user_id == user_id
    ).first()
    if exist:
        if not exist.is_active:
            exist.is_active = True
            log_team_operation(
                db, team_id=team_id, operator_user_id=operator_user_id,
                action="auditor_recover", target_user_id=user_id
            )
            db.commit()
            logger.info(f"recover auditor team={team_id}, user={user_id}")
            return exist
        raise ValueError("该用户已经是本团队审核人")

    auditor = TeamAuditor(team_id=team_id, user_id=user_id)
    db.add(auditor)
    log_team_operation(
        db, team_id=team_id, operator_user_id=operator_user_id,
        action="auditor_add", target_user_id=user_id
    )
    db.commit()
    db.refresh(auditor)
    logger.info(f"add auditor team={team_id}, user={user_id}")
    return auditor

def remove_team_auditor(db: Session, team_id: str, user_id: str, operator_user_id: str):
    auditor = db.query(TeamAuditor).filter(
        TeamAuditor.team_id == team_id,
        TeamAuditor.user_id == user_id,
        TeamAuditor.is_active == True
    ).first()
    if not auditor:
        raise ValueError("该用户不在审核人名单中")
    auditor.is_active = False
    log_team_operation(
        db, team_id=team_id, operator_user_id=operator_user_id,
        action="auditor_remove", target_user_id=user_id
    )
    db.commit()
    logger.info(f"remove auditor team={team_id}, user={user_id}")
    return auditor

def list_team_auditors(db: Session, team_id: str):
    return db.query(TeamAuditor).filter(
        TeamAuditor.team_id == team_id,
        TeamAuditor.is_active == True
    ).all()

def is_team_auditor(db: Session, team_id: str, user_id: str) -> bool:
    return db.query(TeamAuditor).filter(
        TeamAuditor.team_id == team_id,
        TeamAuditor.user_id == user_id,
        TeamAuditor.is_active == True
    ).first() is not None

def create_join_request(db: Session, team_id: str, user_id: str, remark: str = None) -> TeamJoinRequest:
    team = get_team_by_id(db, team_id)
    if not team or team.status != TeamStatus.ENABLE:
        raise ValueError("团队不存在或未启用")
    if not team.allow_join_request:
        raise ValueError("该团队不开放主动申请")
    pending = db.query(TeamJoinRequest).filter(
        and_(TeamJoinRequest.team_id == team_id, TeamJoinRequest.user_id == user_id, TeamJoinRequest.status == JoinRequestStatus.PENDING)
    ).first()
    if pending:
        raise ValueError("已有待处理的加入申请")
    req = TeamJoinRequest(
        team_id=team_id,
        user_id=user_id,
        status=JoinRequestStatus.PENDING,
        remark=remark,
        requested_at=datetime.utcnow()
    )
    db.add(req)
    log_team_operation(
        db,
        team_id=team_id,
        operator_user_id=user_id,
        action="submit_join_request",
        target_user_id=user_id,
        remark=remark
    )
    db.commit()
    db.refresh(req)
    logger.info(f"join request created team={team_id}, user={user_id}")
    return req

def get_join_request_by_id(db: Session, request_id: str) -> TeamJoinRequest | None:
    return db.query(TeamJoinRequest).filter(TeamJoinRequest.request_id == request_id).first()

def list_pending_join_request(db: Session, team_id: str):
    return db.query(TeamJoinRequest).filter(
        and_(TeamJoinRequest.team_id == team_id, TeamJoinRequest.status == JoinRequestStatus.PENDING)
    ).all()

def approve_join_request(db: Session, request_id: str, reviewer_user_id: str, comment: str = None):
    req = get_join_request_by_id(db, request_id)
    if not req:
        raise ValueError("申请不存在")
    if req.status != JoinRequestStatus.PENDING:
        raise ValueError("申请已处理")
    if not is_team_admin(db, req.team_id, reviewer_user_id):
        raise ValueError("仅团队管理员可审批")
    req.status = JoinRequestStatus.APPROVED
    req.reviewed_at = datetime.utcnow()
    req.reviewer_user_id = reviewer_user_id
    req.review_comment = comment
    create_membership(db, req.team_id, req.user_id, UserRole.USER, operator_user_id=reviewer_user_id)
    log_team_operation(
        db,
        team_id=req.team_id,
        operator_user_id=reviewer_user_id,
        action="approve_join",
        target_user_id=req.user_id,
        remark=comment
    )
    db.commit()
    db.refresh(req)
    return req

def reject_join_request(db: Session, request_id: str, reviewer_user_id: str, comment: str = None):
    req = get_join_request_by_id(db, request_id)
    if not req:
        raise ValueError("申请不存在")
    if req.status != JoinRequestStatus.PENDING:
        raise ValueError("申请已处理")
    if not is_team_admin(db, req.team_id, reviewer_user_id):
        raise ValueError("仅团队管理员可审批")
    req.status = JoinRequestStatus.REJECTED
    req.reviewed_at = datetime.utcnow()
    req.reviewer_user_id = reviewer_user_id
    req.review_comment = comment
    log_team_operation(
        db,
        team_id=req.team_id,
        operator_user_id=reviewer_user_id,
        action="reject_join",
        target_user_id=req.user_id,
        remark=comment
    )
    db.commit()
    db.refresh(req)
    return req

def cancel_join_request(db: Session, request_id: str, operator_user_id: str):
    req = get_join_request_by_id(db, request_id)
    if not req:
        raise ValueError("申请不存在")
    if req.status != JoinRequestStatus.PENDING:
        raise ValueError("申请已处理，无法撤销")
    if req.user_id != operator_user_id:
        raise ValueError("只能撤销自己的申请")
    req.status = JoinRequestStatus.CANCELLED
    log_team_operation(
        db,
        team_id=req.team_id,
        operator_user_id=operator_user_id,
        action="cancel_join_request",
        target_user_id=req.user_id
    )
    db.commit()
    db.refresh(req)
    return req

def create_team_invite(db: Session, team_id: str, inviter_user_id: str, invitee_user_id: str, role: UserRole = UserRole.USER, remark: str = None):
    if not is_team_admin(db, team_id, inviter_user_id):
        raise ValueError("仅管理员发起邀请")
    team = get_team_by_id(db, team_id)
    if not team or team.status != TeamStatus.ENABLE:
        raise ValueError("团队不存在或未启用")
    if get_membership(db, team_id, invitee_user_id):
        raise ValueError("对方已是团队成员")
    invite = TeamInvite(
        team_id=team_id,
        inviter_user_id=inviter_user_id,
        invitee_user_id=invitee_user_id,
        role=role.value,
        remark=remark,
        status=InviteStatus.PENDING,
        invited_at=datetime.utcnow()
    )
    db.add(invite)
    log_team_operation(
        db,
        team_id=team_id,
        operator_user_id=inviter_user_id,
        action="invite",
        target_user_id=invitee_user_id,
        after={"role": role.value},
        remark=remark
    )
    db.commit()
    db.refresh(invite)
    logger.info(f"invite created team={team_id}, invitee={invitee_user_id}")
    return invite

def get_invite_by_id(db: Session, invite_id: str) -> TeamInvite | None:
    return db.query(TeamInvite).filter(TeamInvite.invite_id == invite_id).first()

def accept_invite(db: Session, invite_id: str, operator_user_id: str):
    inv = get_invite_by_id(db, invite_id)
    if not inv:
        raise ValueError("邀请不存在")
    if inv.status != InviteStatus.PENDING:
        raise ValueError("邀请已处理")
    if inv.invitee_user_id != operator_user_id:
        raise ValueError("只能接受发给自己的邀请")
    inv.status = InviteStatus.ACCEPTED
    inv.acted_at = datetime.utcnow()
    create_membership(db, inv.team_id, inv.invitee_user_id, UserRole(inv.role), operator_user_id=operator_user_id)
    log_team_operation(
        db,
        team_id=inv.team_id,
        operator_user_id=operator_user_id,
        action="accept_invite",
        target_user_id=inv.invitee_user_id
    )
    db.commit()
    db.refresh(inv)
    return inv

def reject_invite(db: Session, invite_id: str, operator_user_id: str):
    inv = get_invite_by_id(db, invite_id)
    if not inv:
        raise ValueError("邀请不存在")
    if inv.status != InviteStatus.PENDING:
        raise ValueError("邀请已处理")
    if inv.invitee_user_id != operator_user_id:
        raise ValueError("只能拒绝发给自己的邀请")
    inv.status = InviteStatus.REJECTED
    inv.acted_at = datetime.utcnow()
    log_team_operation(
        db,
        team_id=inv.team_id,
        operator_user_id=operator_user_id,
        action="reject_invite",
        target_user_id=inv.invitee_user_id
    )
    db.commit()
    db.refresh(inv)
    return inv

def get_user_teams(db: Session, user_id: str):
    rows = list_user_teams(db, user_id)
    return [row.Team for row in rows]
