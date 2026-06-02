from dataclasses import dataclass
from enum import Enum
from typing import Any, List

from bisheng.knowledge.domain.schemas.knowledge_rag_schema import Metadata


class PipelineStage(Enum):
    LOAD = 1
    TRANSFORM = 2
    INGEST = 10


@dataclass
class PipelineConfig:
    stop_at: PipelineStage = PipelineStage.INGEST


@dataclass
class PipelineResult:
    stage_reached: PipelineStage
    texts: List[str]
    metadatas: List[Metadata]
    parse_type: str
    partitions: Any
    chunking_warning: str = ""
    duration_seconds: float = 0.0

