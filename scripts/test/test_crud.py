# test_crud.py
from db.crud import get_db, create_team, create_user, verify_user_login, create_document, list_docs_by_team, create_chat_session
from db.models import create_tables
import json
import uuid

if __name__ == "__main__":
    create_tables()
    db = next(get_db())
    tid = f"team-{uuid.uuid4()}"
    t = create_team(db, tid, "测试团队")
    print("team ok", t.team_id)

    uid = f"user-{uuid.uuid4()}"
    # ✅ username 也加上uuid，保证每次不重复
    test_username = f"testuser-{uuid.uuid4().hex[:8]}"
    u = create_user(db, uid, tid, test_username, "Test@123456", role="user")
    print("user ok", u.username)

    login_ok = verify_user_login(db, test_username, "Test@123456", tid)
    print("login verify:", login_ok is not None)

    did = f"doc-{uuid.uuid4()}"
    d = create_document(db, did, tid, "测试文档.txt", "txt", "/data/test.txt", chunk_count="5")
    print("doc ok", d.file_name)
    docs = list_docs_by_team(db, tid)
    print("team docs count:", len(docs))

    sid = f"session-{uuid.uuid4()}"
    msg_json = json.dumps([{"role":"user","content":"你好"}])
    sess = create_chat_session(db, sid, tid, uid, "测试对话", messages=msg_json)
    print("session ok", sess.session_id)

    print("✅ CRUD自测全部完成")
