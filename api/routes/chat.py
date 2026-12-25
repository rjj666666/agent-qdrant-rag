import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from langchain_core.messages import HumanMessage

from config.settings import settings
from config.constants import KnowledgeType
from db.base import get_db
from db.crud import get_membership, knowledge_base as kb_crud, team as team_crud, chat_session as session_crud
from db.models import User
from graph.agent_graph import graph
from middleware.auth_middleware import get_current_user
from middleware.limiter import limiter
from schemas import ChatRequest
from utils.logger import logger

router = APIRouter(prefix="/chat", tags=["chat"])

# ---------------------- Response Schema ----------------------
class ChatSessionItem(BaseModel):
    session_id: str
    title: str
    team_id: Optional[str]
    update_time: str

class ChatSessionListResp(BaseModel):
    ok: bool
    list: List[ChatSessionItem]

class ChatSessionDetailResp(BaseModel):
    ok: bool
    session_id: str
    title: str
    team_id: Optional[str]
    messages: str
    update_time: str

class RenameSessionReq(BaseModel):
    title: str

# ---------------------- 提交对话 ----------------------
@router.post("/submit")
@limiter.limit(settings.CHAT_RATE_LIMIT)
def chat_submit(
    request: Request,
    req: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    request.state.limiter_key = f"user:{current_user.user_id}"
    user_id = current_user.user_id
    kb = None
    skip_audit = False

    if not req.question or not req.question.strip():
        raise HTTPException(status_code=400, detail="提问内容不能为空")

    # doc_id 限制：只能搭配 kb_id，不能团队对话用
    if req.doc_id and not req.kb_id:
        raise HTTPException(status_code=400, detail="指定文档对话时必须传入知识库 id")

    if req.kb_id:
        kb = kb_crud.get_kb_by_id(db, req.kb_id)
        if not kb:
            raise HTTPException(status_code=404, detail="知识库不存在")

        allow = kb_crud.check_user_can_access_kb(db, req.kb_id, user_id)
        if not allow:
            raise HTTPException(status_code=403, detail="无权在该知识库提问")

        team_id = kb.team_id

        if kb.knowledge_type == KnowledgeType.PERSONAL.value:
            skip_audit = True
        else:
            if team_id:
                team_cfg = team_crud.get_team_by_id(db, team_id)
                if team_cfg and not team_cfg.enable_team_doc_audit:
                    skip_audit = True
    else:
        team_id = req.team_id
        if not team_id:
            raise HTTPException(status_code=400, detail="未提供 team_id 或 kb_id")

        team_cfg = team_crud.get_team_by_id(db, team_id)
        if not team_cfg:
            raise HTTPException(status_code=404, detail="团队不存在")
        if team_cfg.status != "enable":
            raise HTTPException(status_code=400, detail="团队未启用")

        membership = get_membership(db, team_id, user_id)
        if not membership:
            raise HTTPException(status_code=403, detail="你不属于该团队，无法发起对话")
        skip_audit = False

    thread_id = req.session_id if req.session_id else str(uuid.uuid4())

    sess = session_crud.get_session_by_id(db, thread_id)
    if not sess:
        title = req.question[:30]
        sess = session_crud.create_chat_session(
            db=db,
            session_id=thread_id,
            team_id=team_id,
            ask_user_id=user_id,
            title=title,
            messages=""
        )

    try:
        invoke_payload = {
            "messages": [HumanMessage(content=req.question)],
            "team_id": team_id,
            "ask_user_id": user_id,
            "thread_id": thread_id,
            "skip_audit": skip_audit,
        }
        if kb:
            invoke_payload["kb_id"] = kb.kb_id
            invoke_payload["knowledge_type"] = kb.knowledge_type
            # 把 doc_id 塞进去
            if req.doc_id:
                invoke_payload["doc_id"] = req.doc_id

        invoke_result = graph.invoke(
            invoke_payload,
            config={"configurable": {"thread_id": thread_id}}
        )
        logger.info("==== graph invoke 返回 state ====")
        logger.info(invoke_result)

        if skip_audit:
            answer = invoke_result.get("answer")
            if not answer:
                raise RuntimeError("免审核流程未返回 answer")

            full_messages = invoke_result.get("messages_json", "")
            session_crud.update_session_messages(db, thread_id, messages=full_messages)

            resp = {
                "ok": True,
                "status": "done",
                "session_id": thread_id,
                "answer": answer,
            }
            if kb:
                resp["kb_id"] = kb.kb_id
            if req.doc_id:
                resp["doc_id"] = req.doc_id
            return resp
        else:
            audit_id = invoke_result.get("audit_id")
            if not audit_id:
                raise RuntimeError("graph 执行完成，但是没有生成 audit_id")

            resp = {
                "ok": True,
                "audit_id": audit_id,
                "status": "pending",
                "session_id": thread_id,
                "msg": "已提交，等待审核员审核"
            }
            if kb:
                resp["kb_id"] = kb.kb_id
            if req.doc_id:
                resp["doc_id"] = req.doc_id
            return resp

    except Exception as e:
        logger.error(f"chat graph invoke error {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Agent执行失败: {str(e)}")


# ---------------------- 获取会话列表 ----------------------
@router.get("/sessions", response_model=ChatSessionListResp)
def list_chat_sessions(
    team_id: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    user_id = current_user.user_id
    sess_list = session_crud.list_session_by_user(db, team_id, user_id, limit)

    result = []
    for s in sess_list:
        result.append(ChatSessionItem(
            session_id=s.session_id,
            title=s.title,
            team_id=s.team_id,
            update_time=s.update_time.isoformat()
        ))

    return ChatSessionListResp(ok=True, list=result)

# ---------------------- 获取单条会话详情 ----------------------
@router.get("/session/{session_id}", response_model=ChatSessionDetailResp)
def get_chat_session_detail(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    user_id = current_user.user_id
    sess = session_crud.get_session_by_id(db, session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="会话不存在")
    if sess.ask_user_id != user_id:
        raise HTTPException(status_code=403, detail="无权查看该会话")

    return ChatSessionDetailResp(
        ok=True,
        session_id=sess.session_id,
        title=sess.title,
        team_id=sess.team_id,
        messages=sess.messages,
        update_time=sess.update_time.isoformat()
    )

# ---------------------- 修改会话标题 ----------------------
@router.patch("/session/{session_id}/rename")
def rename_chat_session(
    session_id: str,
    req: RenameSessionReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    user_id = current_user.user_id
    sess = session_crud.get_session_by_id(db, session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="会话不存在")
    if sess.ask_user_id != user_id:
        raise HTTPException(status_code=403, detail="无权修改该会话")

    sess.title = req.title.strip()
    db.commit()
    db.refresh(sess)
    return {"ok": True, "session_id": sess.session_id, "title": sess.title}

# ---------------------- 软删除会话 ----------------------
@router.delete("/session/{session_id}")
def delete_chat_session(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    user_id = current_user.user_id
    sess = session_crud.get_session_by_id(db, session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="会话不存在")
    if sess.ask_user_id != user_id:
        raise HTTPException(status_code=403, detail="无权删除该会话")

    session_crud.delete_session_soft(db, session_id)
    return {"ok": True, "msg": "已删除"}
