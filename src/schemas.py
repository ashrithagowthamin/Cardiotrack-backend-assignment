from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime

class NodeResponse(BaseModel):
    logical_id: str
    heading: str
    level: int
    body_text: str
    parent_logical_id: Optional[str] = None
    content_hash: str

    class Config:
        orm_mode = True
        from_attributes = True

class NodeDetailResponse(NodeResponse):
    children: List[NodeResponse] = []

class DiffResponse(BaseModel):
    logical_id: str
    status: str  # 'added', 'deleted', 'modified', 'unchanged', 'non_existent'
    changed: bool
    diff: str

class SelectionCreate(BaseModel):
    name: str
    logical_ids: List[str]
    version: str

class SelectionResponse(BaseModel):
    id: str
    name: str
    version: str
    logical_ids: List[str]
    created_at: datetime

    class Config:
        from_attributes = True

class TestCaseResponse(BaseModel):
    id: str
    name: str
    steps: List[str]
    expected_result: str
    is_stale: bool
    stale_reason: Optional[str] = None

class TestGenerationResponse(BaseModel):
    generation_id: str
    selection_id: str
    created_at: datetime
    test_cases: List[TestCaseResponse]
