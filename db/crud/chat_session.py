from __future__ import annotations
from sqlalchemy.orm import Session
from sqlalchemy import and_
from db.models import ChatSession
from utils.logger import logger

def create_chat_session(
    db: Session,
    session_id: str,
    team_id: str | None,
    ask_user_id: str,
    title: str,
    messages: str
) -> ChatSession:
    sess = ChatSession(
        session_id=session_id,
        team_id=team_id,
        ask_user_id=ask_user_id,
        title=title,
        messages=messages,
        is_deleted=False
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    logger.info(f"new chat session {session_id} user={ask_user_id}")
    return sess

def get_session_by_id(db: Session, session_id: str) -> ChatSession | None:
    return db.query(ChatSession).filter(and_(ChatSession.session_id == session_id, ChatSession.is_deleted == False)).first()

def list_session_by_user(db: Session, team_id: str | None, ask_user_id: str, limit: int = 50):
    q = db.query(ChatSession).filter(and_(ChatSession.ask_user_id == ask_user_id, ChatSession.is_deleted == False))
    if team_id is not None:
        q = q.filter(ChatSession.team_id == team_id)
    return q.order_by(ChatSession.update_time.desc()).limit(limit).all()

def update_session_messages(db: Session, session_id: str, messages: str, title: str = None):
    sess = get_session_by_id(db, session_id)
    if not sess:
        return None
    sess.messages = messages
    if title is not None:
        sess.title = title
    db.commit()
    db.refresh(sess)
    return sess

def delete_session_soft(db: Session, session_id: str):
    sess = get_session_by_id(db, session_id)
    if not sess:
        return None
    sess.is_deleted = True
    db.commit()
    logger.info(f"soft delete chat session {session_id}")
    return sess

