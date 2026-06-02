from typing import List, Optional

from bisheng.knowledge.domain.models.knowledge_file import KnowledgeFileBase
from pydantic import Field


class KnowledgeFileResp(KnowledgeFileBase):
    id: Optional[int] = Field(default=None)
    title: Optional[str] = Field(default=None, description="Document Summary")
    tags: List[dict] = Field(default_factory=list, description="Knowledge file tags")
