from __future__ import annotations
from sqlalchemy.orm import Session
from sqlalchemy import and_
from config.constants import UserRole
from db.models import User
from db.crud.common import _validate_password_complexity
from utils.logger import logger
from utils.pwd import get_password_hash, verify_password

def create_user(db: Session, user_id: str, username: str, plain_password: str) -> User:
    _validate_password_complexity(plain_password)
    hashed_pwd = get_password_hash(plain_password)
    db_user = User(
        user_id=user_id,
        username=username,
        password_hash=hashed_pwd,
        is_deleted=False
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    logger.info(f"create user {user_id}")
    return db_user

def get_user_by_id(db: Session, user_id: str) -> User | None:
    return db.query(User).filter(and_(User.user_id == user_id, User.is_deleted == False)).first()

def get_user_by_username(db: Session, username: str) -> User | None:
    return db.query(User).filter(and_(User.username == username, User.is_deleted == False)).first()

def verify_user_login(db: Session, username: str, plain_pwd: str) -> User | None:
    user = get_user_by_username(db, username)
    if not user:
        return None
    if verify_password(plain_pwd, user.password_hash):
        return user
    return None

def update_user(db: Session, user_id: str, username: str = None):
    user = get_user_by_id(db, user_id)
    if not user:
        return None
    if username is not None:
        user.username = username
    db.commit()
    db.refresh(user)
    logger.info(f"update user {user_id}")
    return user

def change_user_password(db: Session, user_id: str, new_plain_password: str):
    _validate_password_complexity(new_plain_password)
    user = get_user_by_id(db, user_id)
    if not user:
        return None
    user.password_hash = get_password_hash(new_plain_password)
    db.commit()
    db.refresh(user)
    logger.info(f"change password for user {user_id}")
    return user

def delete_user_soft(db: Session, user_id: str):
    user = get_user_by_id(db, user_id)
    if not user:
        return None
    user.is_deleted = True
    db.commit()
    logger.info(f"soft delete user {user_id}")
    return user
