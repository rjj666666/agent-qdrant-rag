from typing import Annotated, Optional, Sequence, List, Dict, Any
from typing_extensions import TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

class AgentState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], add_messages]
    thread_id: str

    # ==== Phase0新增： 多租户身份字段 ====
    team_id: Optional[str]   # 个人知识库时可以为 None
    ask_user_id: str
    kb_id: Optional[str]
    doc_id: Optional[str]       # 新增
    knowledge_type: Optional[str]
    skip_audit: bool

    # ===== 后置审核配套字段 =====
    answer_draft: Optional[str]
    audit_id: Optional[str]
    answer: Optional[str]
    retrieval_context: Optional[List[Dict[str, Any]]]  # 新增：检索上下文片段
