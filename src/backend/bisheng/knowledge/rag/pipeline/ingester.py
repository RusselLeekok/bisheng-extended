from abc import ABC, abstractmethod

from bisheng.knowledge.rag.pipeline.types import PipelineResult


class PipelineIngester(ABC):
    @abstractmethod
    def ingest(self, result: PipelineResult) -> None:
        pass

