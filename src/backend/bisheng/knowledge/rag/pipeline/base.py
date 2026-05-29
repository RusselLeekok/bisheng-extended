import asyncio
import time
from abc import ABC, abstractmethod
from typing import List

from bisheng.knowledge.rag.pipeline.types import PipelineConfig, PipelineResult, PipelineStage


class BasePipeline(ABC):
    @abstractmethod
    def run(self, config: PipelineConfig = None) -> PipelineResult:
        pass

    async def arun(self, config: PipelineConfig = None) -> PipelineResult:
        return await asyncio.to_thread(self.run, config)


class NormalPipeline(BasePipeline):
    def __init__(self, loader, transformers: List = None, ingesters: List = None):
        self.loader = loader
        self.transformers = transformers or []
        self.ingesters = ingesters or []

    def run(self, config: PipelineConfig = None) -> PipelineResult:
        config = config or PipelineConfig()
        start = time.time()
        result = self.loader.load()
        result.stage_reached = PipelineStage.LOAD
        result.duration_seconds = time.time() - start
        if config.stop_at == PipelineStage.LOAD:
            return result

        for transformer in self.transformers:
            result = transformer.transform(result)
        result.stage_reached = PipelineStage.TRANSFORM
        result.duration_seconds = time.time() - start
        if config.stop_at == PipelineStage.TRANSFORM:
            return result

        for ingester in self.ingesters:
            ingester.ingest(result)
        result.stage_reached = PipelineStage.INGEST
        result.duration_seconds = time.time() - start
        return result

    async def arun(self, config: PipelineConfig = None) -> PipelineResult:
        config = config or PipelineConfig()
        start = time.time()
        if hasattr(self.loader, "aload"):
            result = await self.loader.aload()
        else:
            result = await asyncio.to_thread(self.loader.load)
        result.stage_reached = PipelineStage.LOAD
        result.duration_seconds = time.time() - start
        if config.stop_at == PipelineStage.LOAD:
            return result

        for transformer in self.transformers:
            if hasattr(transformer, "atransform"):
                result = await transformer.atransform(result)
            else:
                result = await asyncio.to_thread(transformer.transform, result)
        result.stage_reached = PipelineStage.TRANSFORM
        result.duration_seconds = time.time() - start
        if config.stop_at == PipelineStage.TRANSFORM:
            return result

        for ingester in self.ingesters:
            if hasattr(ingester, "aingest"):
                await ingester.aingest(result)
            else:
                await asyncio.to_thread(ingester.ingest, result)
        result.stage_reached = PipelineStage.INGEST
        result.duration_seconds = time.time() - start
        return result

