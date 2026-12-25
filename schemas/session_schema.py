# schemas/session_schema.py
from pydantic import BaseModel
from typing import Optional, List, Dict, Any

class SessionSaveReq(BaseModel):
    session_id: str
    title: Optional[str] = None
    messages_json: List[Dict[str, Any]]
