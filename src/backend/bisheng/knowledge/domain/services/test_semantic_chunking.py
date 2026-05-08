import pytest
from langchain.schema.document import Document

from bisheng.knowledge.domain.services.semantic_chunking import (
    SemanticChunkingError,
    SemanticChunkingStrategy,
)


class FakeLLM:
    def __init__(self, response: str):
        self.response = response
        self.last_prompt = ""

    def invoke(self, prompt: str):
        self.last_prompt = prompt
        return type("Response", (), {"content": self.response})()


def test_semantic_chunking_defaults_and_prompt_priority():
    llm = FakeLLM('{"chunks": [{"content": "第一章 总则\\n\\n第一条 内容。"}]}')
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)

    splitter.split_documents([Document(page_content="第一章 总则\n\n第一条 内容。", metadata={})])

    assert splitter.max_chunk_size == 1200
    assert splitter.max_chars_per_request == 100000
    assert "章：如" in llm.last_prompt
    assert "条：如" in llm.last_prompt
    assert llm.last_prompt.index("1. 章") < llm.last_prompt.index("3. 条")
    assert "图片 markdown 是辅助内容：不需要保留" in llm.last_prompt


def test_semantic_chunking_splits_json_chunks():
    text = "Title\n\nFirst paragraph complete.\n\nSecond paragraph complete."
    llm = FakeLLM(
        '{"chunks": [{"content": "Title\\n\\nFirst paragraph complete."}, '
        '{"content": "Second paragraph complete."}]}'
    )
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter.split_documents([Document(page_content=text, metadata={"page": 1})])

    assert [doc.page_content for doc in docs] == [
        "Title\n\nFirst paragraph complete.",
        "Second paragraph complete.",
    ]


def test_semantic_chunking_accepts_fenced_json():
    text = "First paragraph complete.\n\nSecond paragraph complete."
    llm = FakeLLM(
        '```json\n{"chunks": [{"content": "First paragraph complete."}, '
        '{"content": "Second paragraph complete."}]}\n```'
    )
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert len(docs) == 2


def test_semantic_chunking_repairs_invalid_json_backslash_escape():
    text = "Path C:\\tmp\\image.png is preserved."
    llm = FakeLLM('{"chunks": [{"content": "Path C:\\tmp\\image.png is preserved."}]}')
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert docs[0].page_content == text


def test_semantic_chunking_extracts_content_when_json_has_unescaped_quotes():
    text = 'The "quoted" policy stays.'
    llm = FakeLLM('{"chunks": [{"content": "The "quoted" policy stays."}]}')
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert docs[0].page_content == text


def test_semantic_chunking_accepts_top_level_json_array():
    text = "First paragraph complete.\n\nSecond paragraph complete."
    llm = FakeLLM('["First paragraph complete.", "Second paragraph complete."]')
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert [doc.page_content for doc in docs] == [
        "First paragraph complete.",
        "Second paragraph complete.",
    ]


def test_semantic_chunking_accepts_plain_text_response():
    text = "Only one complete paragraph."
    llm = FakeLLM(text)
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert docs[0].page_content == text


def test_semantic_chunking_maps_whitespace_normalized_chunks_to_source_text():
    text = "Policy title\n\nArticle 1: mentor\nqualification rules.\n\nArticle 2: review process."
    llm = FakeLLM(
        '{"chunks": [{"content": "Policy title Article 1: mentor qualification rules."}, '
        '{"content": "Article 2: review process."}]}'
    )
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert docs[0].page_content == "Policy title\n\nArticle 1: mentor\nqualification rules."
    assert docs[1].page_content == "Article 2: review process."


def test_semantic_chunking_maps_punctuation_normalized_chunks_to_source_text():
    text = "Article 1: mentor qualification rules.\n\nArticle 2: review process."
    llm = FakeLLM(
        '{"chunks": [{"content": "Article 1 mentor qualification rules"}, '
        '{"content": "Article 2 review process"}]}'
    )
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert docs[0].page_content == "Article 1: mentor qualification rules"
    assert docs[1].page_content == "Article 2: review process"


def test_semantic_chunking_maps_chunks_when_source_contains_extra_page_header():
    text = (
        "Article 1: mentor qualification rules start. "
        "PAGE 2 HEADER "
        "mentor qualification rules end.\n\n"
        "Article 2: review process."
    )
    llm = FakeLLM(
        '{"chunks": [{"content": "Article 1: mentor qualification rules start. mentor qualification rules end."}, '
        '{"content": "Article 2: review process."}]}'
    )
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert "PAGE 2 HEADER" in docs[0].page_content
    assert docs[1].page_content == "Article 2: review process."


def test_semantic_chunking_maps_chunks_when_llm_omits_page_number_line():
    text = "四、基本条件\n\n第2 页共74 页\n\n申报评聘各系列各级专业技术职务，应具备以下基本条件："
    llm = FakeLLM(
        '{"chunks": [{"content": "四、基本条件\\n\\n申报评聘各系列各级专业技术职务，应具备以下基本条件："}]}'
    )
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert docs[0].page_content.startswith("四、基本条件")
    assert "第2 页共74 页" in docs[0].page_content


def test_semantic_chunking_coverage_ignores_page_number_noise():
    source = "正文内容一。" * 7 + "\n\n第2 页共74 页\n\n"
    ranges = [(0, source.index("\n\n第2"))]

    ratio = SemanticChunkingStrategy._calculate_source_coverage(source, ranges)

    assert ratio == 1.0


def test_semantic_chunking_coverage_deduplicates_overlapping_ranges():
    source = "a" * 100
    ranges = [(0, 49), (25, 74)]

    ratio = SemanticChunkingStrategy._calculate_source_coverage(source, ranges)

    assert ratio == 0.75


def test_semantic_chunking_fills_omitted_source_gaps():
    text = "第一段正文内容。\n\n第二段被模型漏掉的正文内容。\n\n第三段正文内容。"
    llm = FakeLLM(
        '{"chunks": [{"content": "第一段正文内容。"}, {"content": "第三段正文内容。"}]}'
    )
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    contents = [doc.page_content for doc in docs]
    assert "第二段被模型漏掉的正文内容。" in contents
    assert any(doc.metadata.get("semantic_gap_filled") for doc in docs)


def test_semantic_chunking_can_map_chunk_already_covered_by_previous_cursor():
    text = (
        "前置内容。"
        "学科评议组由具有正高职务的相应学科的校内专家和校外专家组成，"
        "每组成员不少于7 人，设组长1 名。学科评议组当年度有效。"
        "后续内容。"
    )
    chunk = (
        "学科评议组由具有正高职务的相应学科的校内专家和校外专家组成，"
        "每组成员不少于7 人，设组长1 名。学科评议组"
    )
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), min_chunk_size=1, chunk_overlap=0)

    start, end = splitter._find_chunk_range(text, chunk, cursor=text.index("后续内容"))

    assert start == text.index("学科评议组")
    assert end > start


def test_semantic_chunking_tolerates_small_omission_between_anchors():
    text = (
        "十、附则\n\n"
        "1.经学校审批脱产访学、进修、离岗创业或开展合作交流的教师（含公费、自费），"
        "在学校批准的期限内可参加学校专业技术职务评聘。\n\n"
        "9.其他有关问题，详见附件10 有关内容说明。\n\n"
        "10.本办法由职改办解释，自印发之日起执行。"
    )
    chunk = text.replace("合作交流的教师", "合作的教师")
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), min_chunk_size=1, chunk_overlap=0)

    start, end = splitter._find_chunk_range(text, chunk, 0)

    assert start == 0
    assert end == len(text) - 1


def test_semantic_chunking_rejects_large_omission_between_anchors():
    text = (
        "十、附则\n\n"
        "1.经学校审批脱产访学、进修、离岗创业或开展合作交流的教师（含公费、自费），"
        "在学校批准的期限内可参加学校专业技术职务评聘。\n\n"
        "2.中间条款应当完整保留，不能被模型跳过。" + "重要内容" * 80 + "\n\n"
        "3.中间条款继续说明评聘要求和执行口径。" + "执行要求" * 80 + "\n\n"
        "9.其他有关问题，详见附件10 有关内容说明。\n\n"
        "10.本办法由职改办解释，自印发之日起执行。"
    )
    chunk = (
        "十、附则\n\n"
        "1.经学校审批脱产访学、进修、离岗创业或开展合作的教师（含公费、自费），"
        "在学校批准的期限内可参加学校专业技术职务评聘。\n\n"
        "9.其他有关问题，详见附件10 有关内容说明。\n\n"
        "10.本办法由职改办解释，自印发之日起执行。"
    )
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), min_chunk_size=1, chunk_overlap=0)

    assert splitter._find_chunk_range(text, chunk, 0) == (-1, -1)


def test_semantic_chunking_rejects_invalid_json():
    splitter = SemanticChunkingStrategy(llm=FakeLLM("not json"), chunk_overlap=0)

    with pytest.raises(SemanticChunkingError):
        splitter.split_documents([Document(page_content="First paragraph complete.", metadata={})])


def test_semantic_chunking_rejects_rewritten_content():
    text = "First paragraph complete.\n\nSecond paragraph complete."
    llm = FakeLLM(
        '{"chunks": [{"content": "Rewritten paragraph."}, '
        '{"content": "Second paragraph complete."}]}'
    )
    splitter = SemanticChunkingStrategy(llm=llm, chunk_overlap=0)

    with pytest.raises(SemanticChunkingError):
        splitter.split_documents([Document(page_content=text, metadata={})])


def test_semantic_chunking_accepts_unmapped_table_chunk():
    text = "前置正文。"
    table = (
        "**9.国际标准和中国标准分**表9.标准分计算\n"
        "| 标准分类 | 计算单位 | 分值 |\n"
        "| 国家标准 | 项 | 100 |"
    )
    llm = FakeLLM(
        '{"chunks": [{"content": "前置正文。"}, {"content": "'
        + table.replace("\n", "\\n")
        + '"}]}'
    )
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert any("| 标准分类 | 计算单位 | 分值 |" in doc.page_content for doc in docs)
    assert any(doc.metadata.get("semantic_unmapped_table") for doc in docs)


def test_semantic_chunking_table_detection_does_not_use_business_keywords():
    assert not SemanticChunkingStrategy._is_table_like_chunk("科研工作量标准分计算说明。")
    assert SemanticChunkingStrategy._is_table_like_chunk("A  B  C\n1  2  3")


def test_semantic_chunking_ignores_unmapped_chunk_when_coverage_is_enough():
    text = "a" * 80 + "b" * 20
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=0)

    splitter._validate_chunks(["a" * 80, "rewritten content"], text)


def test_semantic_chunking_still_rejects_when_no_chunk_can_be_mapped():
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=0)

    with pytest.raises(SemanticChunkingError, match="no mappable chunks"):
        splitter._validate_chunks(["rewritten content"], "source text")


def test_semantic_chunking_create_documents_skips_unmapped_chunk():
    text = "第一条 正文内容。\n\n第二条 后续内容。"
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter._create_documents(
        Document(page_content=text, metadata={}),
        ["第一条 正文内容。", "rewritten content", "第二条 后续内容。"],
    )

    assert len(docs) == 2
    assert docs[0].page_content == "第一条 正文内容。"
    assert docs[1].page_content.endswith("第二条 后续内容。")
    assert all("rewritten content" not in doc.page_content for doc in docs)


def test_semantic_chunking_post_process_no_longer_adds_character_overlap():
    llm = FakeLLM("{}")
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=2, max_chunk_size=5, chunk_overlap=2)

    chunks = splitter._post_process(["abcdefg.", "hi"])

    assert chunks == ["abcdefg.", "hi"]


def test_semantic_chunking_stores_overlap_context_in_metadata():
    source = "第一段开头。这是一段较长的连续正文，用来提供上下文。\n\n第二段正文继续说明。"
    previous_start = source.index("第一段")
    previous_end = source.index("上下文。") + len("上下文。") - 1
    current_start = source.index("第二段")
    docs = [
        Document(
            page_content=source[previous_start:previous_end + 1],
            metadata={"source_start": previous_start, "source_end": previous_end},
        ),
        Document(
            page_content=source[current_start:],
            metadata={"source_start": current_start, "source_end": len(source) - 1},
        ),
    ]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=8)

    result = splitter._add_overlap_context(docs, source)

    assert result[1].page_content == "第二段正文继续说明。"
    assert result[1].metadata["overlap_context"] == "第一段开头。这是一段较长的连续正文，用来提供上下文。"


def test_semantic_chunking_skips_overlap_context_when_next_chunk_starts_article():
    source = "第一条 旧条文\n旧条文最后半句。\n\n第二条 新条文\n新条文正文。"
    previous_start = source.index("旧条文最后")
    previous_end = source.index("。\n\n第二条")
    current_start = source.index("第二条")
    docs = [
        Document(page_content="旧条文最后半句。", metadata={"source_start": previous_start, "source_end": previous_end}),
        Document(page_content="第二条 新条文\n新条文正文。", metadata={"source_start": current_start, "source_end": len(source) - 1}),
    ]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=80)

    result = splitter._add_overlap_context(docs, source)

    assert "overlap_context" not in result[1].metadata
    assert result[1].page_content.startswith("第二条 新条文")


def test_semantic_chunking_removes_image_markdown():
    text = "![image_1](C:\\tmp\\image_1.jpeg)\n第一条 正文内容。"
    llm = FakeLLM(
        '{"chunks": [{"content": "![image_1](C:\\\\\\\\tmp\\\\\\\\image_1.jpeg)\\n第一条 正文内容。"}]}'
    )
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert len(docs) == 1
    assert docs[0].page_content.startswith("第一条 正文内容。")
    assert "![" not in docs[0].page_content
    assert "C:\\tmp\\image_1.jpeg" not in docs[0].page_content


def test_semantic_chunking_allows_llm_to_omit_image_markdown():
    text = "![image_1](C:\\tmp\\very\\long\\image_1.jpeg)\n第一条 正文内容。"
    llm = FakeLLM('{"chunks": [{"content": "第一条 正文内容。"}]}')
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert [doc.page_content for doc in docs] == ["第一条 正文内容。"]


def test_semantic_chunking_expands_mid_sentence_start_to_structure_boundary():
    text = "第一条 This is a complete sentence.\n\n第二条 Next sentence."
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), min_chunk_size=1, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    docs = splitter._create_documents(
        Document(page_content=text, metadata={}),
        ["This is a complete sentence.", "第二条 Next sentence."],
    )

    assert docs[0].page_content.startswith("第一条")
    assert docs[0].page_content.endswith("This is a complete sentence.")


def test_semantic_chunking_splits_final_mapped_content_by_max_size():
    text = "第一条 " + "a" * 40 + "。第二条 " + "b" * 40 + "。"
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), min_chunk_size=1, max_chunk_size=25, chunk_overlap=0)
    splitter.small_chunk_merge_size = 1

    chunks = splitter._finalize_page_content(text)

    assert len(chunks) > 1
    assert all(len(chunk) <= 25 for chunk in chunks)


def test_semantic_chunking_adds_title_context_from_source_start_only():
    source = "第一章 总则\n\n第一条 适用范围\n申请人应当满足条件。"
    start = source.index("申请人")
    docs = [Document(page_content="申请人应当满足条件。", metadata={"source_start": start, "source_end": len(source) - 1})]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=80)

    result = splitter._add_title_context(docs, source)

    assert result[0].page_content == "第一条 适用范围\n\n申请人应当满足条件。"
    assert result[0].metadata["title_context"] == "第一条 适用范围"


def test_semantic_chunking_does_not_reuse_previous_chunk_title():
    source = "第一条 旧标题\n旧正文。\n\n第二条 新标题\n新正文。"
    first_start = source.index("旧正文")
    second_start = source.index("新正文")
    docs = [
        Document(page_content="旧正文。", metadata={"source_start": first_start, "source_end": first_start + 3}),
        Document(page_content="新正文。", metadata={"source_start": second_start, "source_end": second_start + 3}),
    ]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=80)

    result = splitter._add_title_context(docs, source)

    assert result[1].page_content.startswith("第二条 新标题\n\n新正文。")
    assert "旧标题" not in result[1].page_content


def test_semantic_chunking_does_not_use_next_chunk_title():
    source = "前置正文。\n\n第二条 下一个标题\n后续正文。"
    start = source.index("前置正文")
    docs = [Document(page_content="前置正文。", metadata={"source_start": start, "source_end": start + 4})]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=80)

    result = splitter._add_title_context(docs, source)

    assert result[0].page_content == "前置正文。"


def test_semantic_chunking_does_not_treat_body_sentence_as_title():
    source = "这是普通正文句子。\n后续内容。"
    start = source.index("后续内容")
    docs = [Document(page_content="后续内容。", metadata={"source_start": start, "source_end": len(source) - 1})]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=80)

    result = splitter._add_title_context(docs, source)

    assert result[0].page_content == "后续内容。"


def test_semantic_chunking_does_not_treat_body_requirement_line_as_title():
    source = "申请人应当满足要求\n后续内容。"
    start = source.index("后续内容")
    docs = [Document(page_content="后续内容。", metadata={"source_start": start, "source_end": len(source) - 1})]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=80)

    result = splitter._add_title_context(docs, source)

    assert result[0].page_content == "后续内容。"


def test_semantic_chunking_preserves_source_offsets():
    text = "第一条 适用范围\n申请人应当满足条件。"
    llm = FakeLLM('{"chunks": [{"content": "第一条 适用范围\\n申请人应当满足条件。"}]}')
    splitter = SemanticChunkingStrategy(llm=llm, min_chunk_size=1, chunk_overlap=0)

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert docs[0].metadata["source_start"] == 0
    assert docs[0].metadata["source_end"] == len(text) - 1


def test_semantic_chunking_merges_small_plain_chunk_to_previous():
    source = "第一条 " + "a" * 320 + "。\n\n补充说明。"
    docs = [
        Document(page_content="第一条 " + "a" * 320 + "。", metadata={}),
        Document(page_content="补充说明。", metadata={}),
    ]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=0)

    result = splitter._merge_small_documents(docs, source)

    assert len(result) == 1
    assert "补充说明。" in result[0].page_content


def test_semantic_chunking_merges_first_small_plain_chunk_to_next():
    source = "简短说明。\n\n第一条 " + "a" * 320 + "。"
    docs = [
        Document(page_content="简短说明。", metadata={}),
        Document(page_content="第一条 " + "a" * 320 + "。", metadata={}),
    ]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=0)

    result = splitter._merge_small_documents(docs, source)

    assert len(result) == 1
    assert result[0].page_content.startswith("简短说明。")
    assert "第一条" in result[0].page_content


def test_semantic_chunking_merges_title_page_and_noncritical_short_clause():
    source = "第一章 总则\n\n第一条 适用范围。\n\n第二条 " + "a" * 320 + "。"
    docs = [
        Document(page_content="第一章 总则", metadata={}),
        Document(page_content="第一条 适用范围。", metadata={}),
        Document(page_content="第二条 " + "a" * 320 + "。", metadata={}),
    ]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=0)

    result = splitter._merge_small_documents(docs, source)

    assert len(result) == 1
    assert "第一章 总则" in result[0].page_content
    assert "第一条 适用范围。" in result[0].page_content


def test_semantic_chunking_keeps_critical_short_clause():
    source = "第一条 申请人必须满足导师资格条件。\n\n第二条 " + "a" * 320 + "。"
    docs = [
        Document(page_content="第一条 申请人必须满足导师资格条件。", metadata={}),
        Document(page_content="第二条 " + "a" * 320 + "。", metadata={}),
    ]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=0)

    result = splitter._merge_small_documents(docs, source)

    assert result[0].page_content == "第一条 申请人必须满足导师资格条件。"
    assert result[1].page_content.startswith("第二条")


def test_semantic_chunking_supports_chinese_numbered_generic_headings():
    source = "一、导师资格认定\n申请人应当满足要求。"
    start = source.index("申请人")
    docs = [
        Document(page_content="申请人应当满足要求。", metadata={"source_start": start, "source_end": len(source) - 1}),
    ]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=0)

    result = splitter._add_title_context(docs, source)

    assert result[0].page_content.startswith("一、导师资格认定\n\n申请人应当满足要求。")


def test_semantic_chunking_supports_decimal_generic_headings():
    source = "1.1 导师资格认定\n申请人应当满足要求。"
    start = source.index("申请人")
    docs = [
        Document(page_content="申请人应当满足要求。", metadata={"source_start": start, "source_end": len(source) - 1}),
    ]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=0)

    result = splitter._add_title_context(docs, source)

    assert result[0].page_content.startswith("1.1 导师资格认定\n\n申请人应当满足要求。")


def test_semantic_chunking_supports_named_policy_headings():
    source = "任职资格基本条件\n申请人应当满足要求。"
    start = source.index("申请人")
    docs = [
        Document(page_content="申请人应当满足要求。", metadata={"source_start": start, "source_end": len(source) - 1}),
    ]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=0)

    result = splitter._add_title_context(docs, source)

    assert result[0].page_content.startswith("任职资格基本条件\n\n申请人应当满足要求。")


def test_semantic_chunking_supports_named_policy_heading_as_structure_title():
    source = "任职资格基本条件\n申请人应当满足要求。"
    docs = [Document(page_content=source, metadata={"source_start": 0, "source_end": len(source) - 1})]
    splitter = SemanticChunkingStrategy(llm=FakeLLM("{}"), chunk_overlap=0)

    result = splitter._add_title_context(docs, source)

    assert result[0].page_content.count("任职资格基本条件") == 1
