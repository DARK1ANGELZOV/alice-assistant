from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

class AliceRequestSession(BaseModel):
    session_id: str
    user_id: str = Field(..., alias="user_id")

class AliceRequestPayload(BaseModel):
    command: str
    original_utterance: str

class AliceRequest(BaseModel):
    meta: Dict[str, Any]
    request: AliceRequestPayload
    session: AliceRequestSession
    version: str

class AliceResponsePayload(BaseModel):
    text: str
    end_session: bool = False

class AliceResponse(BaseModel):
    response: AliceResponsePayload
    version: str = "1.0"