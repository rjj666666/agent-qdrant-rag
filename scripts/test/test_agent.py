from langchain_core.messages import HumanMessage
from graph.agent_graph import graph

thread_id = "thread-test-001"
team_id = "team-001"
ask_user_id = "user-001"

initial_state = {
    "messages": [HumanMessage(content="RAG是什么？")],
    "thread_id": thread_id,
    "team_id": team_id,
    "ask_user_id": ask_user_id,
    "answer_draft": None,
    "audit_id": None
}

config = {
    "configurable": {
        "thread_id": thread_id
    }
}

result = graph.invoke(initial_state, config=config)
print("="*50)
print("完整返回state keys：", list(result.keys()))
print("audit_id：", result.get("audit_id"))
print("answer_draft：", result.get("answer_draft"))
print("="*50)
