# test_phase0.py
from langchain_core.messages import HumanMessage
from graph.agent_graph import graph
from db.models import create_tables, SessionLocal
from db.crud import create_team, create_user, list_audit_records, get_team_by_id, get_user_by_id
import uuid

# 测试配置
TEST_TEAM_ID = "team-001"
TEST_TEAM_NAME = "测试A团队"
TEST_USER_ID = "user-a001"
TEST_USER_NAME = "测试用户A"
THREAD_ID = "test-thread-01"


def init_test_data():
    """初始化测试团队、用户，先建表"""
    create_tables()
    db = SessionLocal()
    try:
        # 避免重复创建
        if get_team_by_id(db, TEST_TEAM_ID) is None:
            create_team(db, team_id=TEST_TEAM_ID, team_name=TEST_TEAM_NAME, status="enable")
        if get_user_by_id(db, TEST_USER_ID) is None:
            create_user(db, user_id=TEST_USER_ID, team_id=TEST_TEAM_ID, username=TEST_USER_NAME, role="user")
        print("✅ 测试数据初始化完成：team={}, user={}".format(TEST_TEAM_ID, TEST_USER_ID))
    finally:
        db.close()
    return db


def run_normal_case():
    """Case1：正常流程，校验通过，生成草稿写入审计台账 pending"""
    print("\n===== Case1 正常对话（同团队合法用户） =====")
    input_state = {
        "messages": [HumanMessage(content="知识库里面有什么文档？")],
        "team_id": TEST_TEAM_ID,
        "ask_user_id": TEST_USER_ID
    }
    config = {"configurable": {"thread_id": THREAD_ID}}
    result = graph.invoke(input_state, config=config)
    print("👉 answer_draft：", result.get("answer_draft"))
    print("👉 audit_id：", result.get("audit_id"))
    print("👉 messages长度：", len(result["messages"]))
    return result


def run_bad_team_case():
    """Case2：团队不存在"""
    print("\n===== Case2 团队不存在 =====")
    input_state = {
        "messages": [HumanMessage(content="你好")],
        "team_id": "team-not-exist",
        "ask_user_id": TEST_USER_ID
    }
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    result = graph.invoke(input_state, config=config)
    print("👉 返回消息：", result["messages"][-1].content)


def run_disabled_team_case():
    """Case3：团队禁用（先建一个禁用团队+用户）"""
    print("\n===== Case3 团队已禁用 =====")
    db = SessionLocal()
    try:
        disable_team_id = "team-disabled"
        disable_user_id = "user-disabled"
        if get_team_by_id(db, disable_team_id) is None:
            create_team(db, disable_team_id, "被禁用团队", status="disable")
        if get_user_by_id(db, disable_user_id) is None:
            create_user(db, disable_user_id, disable_team_id, "禁用团队用户")

        input_state = {
            "messages": [HumanMessage(content="你好")],
            "team_id": disable_team_id,
            "ask_user_id": disable_user_id
        }
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        result = graph.invoke(input_state, config=config)
        print("👉 返回消息：", result["messages"][-1].content)
    finally:
        db.close()


def run_cross_team_case():
    """Case4：用户存在，但不属于传入team_id（跨团队越权）"""
    print("\n===== Case4 跨团队越权测试 =====")
    other_team_id = "team-other"
    db = SessionLocal()
    try:
        if get_team_by_id(db, other_team_id) is None:
            create_team(db, other_team_id, "其他团队")
        # TEST_USER_ID 属于 team-001，现在给他传入 other_team_id
        input_state = {
            "messages": [HumanMessage(content="你好")],
            "team_id": other_team_id,
            "ask_user_id": TEST_USER_ID
        }
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        result = graph.invoke(input_state, config=config)
        print("👉 返回消息：", result["messages"][-1].content)
    finally:
        db.close()


def show_audit_list():
    """打印审计台账，验证audit_record落库，支持CSV导出数据源"""
    print("\n===== 审计台账列表（audit_record） =====")
    db = SessionLocal()
    try:
        records = list_audit_records(db, team_id=TEST_TEAM_ID)
        for rec in records:
            print(f"audit_id={rec.audit_id} | status={rec.status} | question={rec.question} | answer={rec.answer_draft[:60]}...")
    finally:
        db.close()


if __name__ == "__main__":
    init_test_data()
    run_normal_case()
    run_bad_team_case()
    run_disabled_team_case()
    run_cross_team_case()
    show_audit_list()
    print("\n🎉 Phase0 测试脚本跑完！")
