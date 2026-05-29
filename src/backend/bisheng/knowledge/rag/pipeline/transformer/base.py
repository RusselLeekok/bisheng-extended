from abc import ABC, abstractmethod

from bisheng.knowledge.rag.pipeline.types import PipelineResult


class PipelineTransformer(ABC):
    @abstractmethod
    def transform(self, result: PipelineResult) -> PipelineResult:
        pass


class IdentityTransformer(PipelineTransformer):
    def transform(self, result: PipelineResult) -> PipelineResult:
        return result

