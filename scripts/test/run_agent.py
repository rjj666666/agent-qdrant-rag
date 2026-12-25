import uuid
from graph import graph
from langchain_core.messages import HumanMessage, AIMessage

if __name__ == "__main__":
    print("✅ Agent启动，输入exit退出")
    while True:
        user_q = input("\n你：")
        if user_q.strip() == "exit":
            break
        # 每次对话生成独立thread_id，放在config
        thread_id = str(uuid.uuid4())
        config = {"configurable": {"thread_id": thread_id}}
        input_data = {
            "messages": [HumanMessage(content=user_q)]
        }
        for chunk in graph.stream(input_data, config=config):
            for node_name, value in chunk.items():
                msg = value["messages"][-1]
                if isinstance(msg, AIMessage):
                    if msg.tool_calls:
                        print(f"\n【待审批】工具：{msg.tool_calls[0]['name']}")
                        approve = input("是否允许执行 y/n：")
                        if approve.strip().lower() == "y":
                            for resume_chunk in graph.stream(None, config=config):
                                for r_node, r_val in resume_chunk.items():
                                    r_msg = r_val["messages"][-1]
                                    if isinstance(r_msg, AIMessage) and not r_msg.tool_calls:
                                        print(f"Agent：{r_msg.content}")
                        else:
                            print("❌ 拒绝本次工具调用")
                    else:
                        print(f"Agent：{msg.content}")
