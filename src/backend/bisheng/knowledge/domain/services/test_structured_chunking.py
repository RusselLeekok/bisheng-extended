from langchain.schema.document import Document

from bisheng.knowledge.domain.services.structured_chunking import StructuredChunkingStrategy


def test_structured_chunking_keeps_section_boundaries():
    text = (
        "一、基本条件\n"
        "申请人应当满足基本条件。继续说明基本条件。\n\n"
        "二、评聘程序\n"
        "申报人提交材料。学院组织评审。"
    )
    splitter = StructuredChunkingStrategy()

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert len(docs) == 2
    assert docs[0].metadata["section_path"] == "一、基本条件"
    assert docs[1].metadata["section_path"] == "二、评聘程序"
    assert "二、评聘程序" not in docs[0].page_content


def test_structured_chunking_uses_size_defaults():
    splitter = StructuredChunkingStrategy()

    assert splitter.min_chunk_size == 100
    assert splitter.target_chunk_size == 500
    assert splitter.max_chunk_size == 1200
    assert splitter.overlap_size == 50


def test_structured_chunking_isolates_appendix():
    text = (
        "三、附则\n"
        "本办法自发布之日起执行。\n\n"
        "附件1 刊物目录\n"
        "一、自然科学刊物\n"
        "目录正文。"
    )
    splitter = StructuredChunkingStrategy()

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert docs[0].metadata["sub_document"] == "正文"
    assert docs[1].metadata["sub_document"] == "附件1 刊物目录"
    assert docs[1].metadata["chunk_type"] == "appendix"
    assert "附件1 刊物目录" not in docs[0].page_content


def test_structured_chunking_builds_table_chunk_with_context_and_note():
    text = (
        "二、科研工作量计算办法\n"
        "5. 学术论文分\n"
        "表5 学术论文分计算\n"
        "| 类别 | 计算单位 | 分值 |\n"
        "|---|---|---|\n"
        "| T1类自然科学学术刊物 | 篇 | 200 |\n"
        "| T1类社会科学学术刊物 | 篇 | 300 |\n"
        "注：期刊分区按照学校文件执行。\n\n"
        "6. 咨询调研报告分\n"
        "报告正文。"
    )
    splitter = StructuredChunkingStrategy()

    docs = splitter.split_documents([Document(page_content=text, metadata={})])
    table_doc = next(doc for doc in docs if doc.metadata["chunk_type"] == "table")

    assert table_doc.metadata["table_name"] == "表5 学术论文分计算"
    assert table_doc.metadata["section_path"].endswith("5. 学术论文分 > 表5 学术论文分计算")
    assert "类别" in table_doc.page_content
    assert "注：期刊分区按照学校文件执行。" in table_doc.page_content
    assert "6. 咨询调研报告分" not in table_doc.page_content


def test_structured_chunking_fills_blank_merged_cells_conservatively():
    lines = [
        "| 项目级别 | 项目等级 | 分值 |",
        "|---|---|---|",
        "| 国家级 | 重大项目 | 6000 |",
        "|  | 重点项目 | 4000 |",
    ]

    normalized = StructuredChunkingStrategy._normalize_markdown_table(lines)

    assert normalized[-1] == "| 国家级 | 重点项目 | 4000 |"


def test_structured_chunking_splits_catalog_with_repeated_context():
    rows = "\n".join(f"| {index} | 期刊{index} | CN{index} |" for index in range(1, 46))
    text = (
        "附件1 自然科学T1类学术刊物目录\n"
        "表1 期刊目录\n"
        "| 序号 | 期刊名称 | CN刊号 |\n"
        "|---|---|---|\n"
        f"{rows}"
    )
    splitter = StructuredChunkingStrategy()

    docs = splitter.split_documents([Document(page_content=text, metadata={})])
    catalog_docs = [doc for doc in docs if doc.metadata["chunk_type"] == "catalog"]

    assert len(catalog_docs) == 2
    assert catalog_docs[0].metadata["row_range"] == "1-30"
    assert catalog_docs[1].metadata["row_range"] == "31-45"
    assert "序号" in catalog_docs[1].page_content
    assert "表1 期刊目录" in catalog_docs[1].page_content


def test_structured_chunking_quality_flags_dirty_table_prefix():
    splitter = StructuredChunkingStrategy()
    metadata = {"chunk_type": "text", "section_path": "一、测试", "source_start": 0, "source_end": 20}

    flags = splitter._quality_flags(metadata, "| T4类期刊 | 篇 | 20 |\n6. 咨询调研报告分")

    assert "dirty_table_prefix" in flags


def test_structured_chunking_source_offsets_are_chunk_specific():
    text = "一、测试\n第一段内容。\n\n第二段内容。"
    splitter = StructuredChunkingStrategy()

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert docs[0].metadata["source_start"] == text.index("第一段")
    assert docs[0].metadata["source_end"] == len(text) - 1


def test_structured_chunking_merges_short_text_in_same_section():
    splitter = StructuredChunkingStrategy()
    docs = _same_section_short_docs()

    merged = splitter._merge_small_text_documents(docs, Document(page_content="x" * 300, metadata={}))

    assert len(merged) == 1
    assert merged[0].metadata["source_start"] == 0
    assert merged[0].metadata["source_end"] == 110
    assert "第二段继续解释" in merged[0].page_content


def test_structured_chunking_bracket_explanation_is_clause_not_heading():
    text = (
        "一、学术刊物分类\n"
        "（1）发表在学校认定的社会科学T2-A期刊上的有关思想政治教育类论文均为思政类T2-A期刊论文。\n"
        "（2）除上述期刊外，以下5种期刊为思政类T2-A期刊。"
    )
    splitter = StructuredChunkingStrategy()

    blocks = splitter._parse_blocks(text)
    splitter._apply_structure_context(blocks)
    heading_titles = [block.title for block in blocks if block.block_type == "heading"]
    clause_blocks = [block for block in blocks if block.block_type == "clause"]

    assert "（1）发表在学校认定的社会科学T2-A期刊上的有关思想政治教育类论文均为思政类T2-A期刊论文。" not in heading_titles
    assert len(clause_blocks) == 1
    assert all(block.section_path == ["一、学术刊物分类"] for block in clause_blocks)


def test_structured_chunking_filters_isolated_page_number():
    text = "一、测试章节\n测试内容。\n11\n继续测试内容。"
    splitter = StructuredChunkingStrategy()

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert "11" not in StructuredChunkingStrategy._strip_display_headers(docs[0].page_content)


def test_structured_chunking_does_not_merge_text_across_table():
    text = (
        "一、测试章节\n"
        "表1 测试表格\n"
        "| 列A | 列B |\n"
        "|---|---|\n"
        "| A | B |\n"
        "表后正文说明。"
    )
    splitter = StructuredChunkingStrategy()

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert any(doc.metadata["chunk_type"] == "table" for doc in docs)
    assert not any(
        doc.metadata["chunk_type"] == "table" and "表后正文说明" in doc.page_content
        for doc in docs
    )


class FakeBoundaryLLM:
    def __init__(self, content: str):
        self.content = content
        self.calls = 0

    def invoke(self, prompt: str):
        self.calls += 1
        self.last_prompt = prompt
        return type("Response", (), {"content": self.content})()


def test_structured_boundary_llm_allows_uncertain_short_merge():
    llm = FakeBoundaryLLM('{"can_merge": true, "reason": "same clause", "risk_flags": []}')
    splitter = StructuredChunkingStrategy(boundary_llm=llm)
    docs = _boundary_candidate_docs()

    merged = splitter._merge_small_text_documents(docs, Document(page_content="x" * 300, metadata={}))

    assert llm.calls == 1
    assert len(merged) == 1
    assert "（2）后续仍是同一说明项" in merged[0].page_content


def test_structured_boundary_llm_rejects_uncertain_short_merge():
    llm = FakeBoundaryLLM('{"can_merge": false, "reason": "risk", "risk_flags": ["mixed_topic"]}')
    splitter = StructuredChunkingStrategy(boundary_llm=llm)
    docs = _boundary_candidate_docs()

    merged = splitter._merge_small_text_documents(docs, Document(page_content="x" * 300, metadata={}))

    assert llm.calls == 1
    assert len(merged) == 2


def test_structured_boundary_llm_invalid_response_rejects_merge():
    llm = FakeBoundaryLLM("not json")
    splitter = StructuredChunkingStrategy(boundary_llm=llm)
    docs = _boundary_candidate_docs()

    merged = splitter._merge_small_text_documents(docs, Document(page_content="x" * 300, metadata={}))

    assert llm.calls == 1
    assert len(merged) == 2


def test_structured_uses_llm_to_refine_overlong_same_section_text():
    first_part = "甲" * 1700
    second_part = "乙" * 1700
    text = f"一、测试章节\n{first_part}{second_part}"
    response = {
        "chunks": [
            {"content": first_part},
            {"content": second_part},
        ]
    }
    llm = FakeBoundaryLLM(__import__("json").dumps(response, ensure_ascii=False))
    splitter = StructuredChunkingStrategy(boundary_llm=llm)

    docs = splitter.split_documents([Document(page_content=text, metadata={})])

    assert llm.calls == 1
    assert len(docs) == 2
    assert docs[0].metadata["section_path"] == "一、测试章节"
    assert docs[0].metadata["source_start"] == text.index(first_part)
    assert docs[1].metadata["source_start"] == text.index(second_part)


def test_structured_semantic_refine_prompt_puts_full_reference_before_target():
    text = "一、测试章节\n" + "甲" * 1700 + "乙" * 1700
    llm = FakeBoundaryLLM('{"chunks": [{"content": "' + "甲" * 1700 + '"}, {"content": "' + "乙" * 1700 + '"}]}')
    splitter = StructuredChunkingStrategy(boundary_llm=llm)

    splitter.split_documents([Document(page_content=text, metadata={})])

    assert "【全文参考开始】" in llm.last_prompt
    assert "【待拆分文本】" in llm.last_prompt
    assert llm.last_prompt.index("【全文参考开始】") < llm.last_prompt.index("【待拆分文本】")
    assert text in llm.last_prompt


def test_structured_semantic_refine_reference_is_capped_at_80000_chars():
    text = "一、测试章节\n" + "甲" * 1700 + "乙" * 1700
    full_reference = "参" * 80050
    llm = FakeBoundaryLLM('{"chunks": [{"content": "' + "甲" * 1700 + '"}, {"content": "' + "乙" * 1700 + '"}]}')
    splitter = StructuredChunkingStrategy(boundary_llm=llm)
    block = type(
        "Block",
        (),
        {
            "doc_title": "一、测试章节",
            "sub_document": "正文",
            "section_path": ["一、测试章节"],
        },
    )()

    prompt = splitter._build_semantic_split_prompt(text, block, full_reference)
    reference = prompt.split("【全文参考开始】\n", 1)[1].split("\n【全文参考结束】", 1)[0]

    assert len(reference) == 80000


def _boundary_candidate_docs():
    base_metadata = {
        "doc_title": "一、学术刊物分类",
        "sub_document": "正文",
        "section_path": "一、学术刊物分类",
        "chunk_type": "text",
        "quality_score": 100,
        "quality_flags": "",
    }
    first = Document(
        page_content="上一段说明同一条款因为 PDF 换页被截断，需要继续阅读。",
        metadata={**base_metadata, "source_start": 0, "source_end": 50, "parent_start": 0, "parent_end": 50},
    )
    second = Document(
        page_content="（2）后续仍是同一说明项的补充内容，并没有进入新章节。",
        metadata={**base_metadata, "source_start": 52, "source_end": 110, "parent_start": 52, "parent_end": 110},
    )
    return [first, second]


def _same_section_short_docs():
    base_metadata = {
        "doc_title": "一、学术刊物分类",
        "sub_document": "正文",
        "section_path": "一、学术刊物分类",
        "chunk_type": "text",
        "quality_score": 100,
        "quality_flags": "",
    }
    first = Document(
        page_content="第一段说明内容较短，但是属于同一章节，应当与后续说明合并。",
        metadata={**base_metadata, "source_start": 0, "source_end": 50, "parent_start": 0, "parent_end": 50},
    )
    second = Document(
        page_content="第二段继续解释同一章节的认定范围，避免生成过短 chunk。",
        metadata={**base_metadata, "source_start": 52, "source_end": 110, "parent_start": 52, "parent_end": 110},
    )
    return [first, second]
