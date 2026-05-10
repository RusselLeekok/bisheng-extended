# BISHENG 知识库语义切分逻辑详解

## 一、整体架构概览

语义切分（Semantic Chunking）是 BISHENG 知识库文档处理流水线中的核心环节，负责将文档解析后的长文本智能地分割为语义完整的 chunks，为后续向量化存储提供结构化输入。

**关键文件：**
- `src/backend/bisheng/knowledge/domain/services/embedding_chunking.py` — `EmbeddingChunkingStrategy` 核心实现（364 行）
- `src/backend/bisheng/api/services/knowledge_imp.py` — 调度入口 `_split_documents_by_strategy`（约 990-1103 行）
- `src/backend/bisheng/api/services/knowledge_imp.py` — `read_chunk_text` 主入口（约 1106-1347 行）

---

## 二、切分策略总览

系统支持 3 种切分策略，通过 `chunking_strategy` 参数控制：

| 策略值 | 名称 | 说明 | 触发条件 |
|--------|------|------|----------|
| 1 | 固定切分 | 按分隔符（如 `\n`、`。`、`！`）逐级切分，固定大小+重叠 | `chunking_strategy=1` |
| 2 | 语义切分 | 用 Embedding 模型计算相邻句子相似度，低于阈值则断开 | `chunking_strategy=2` |
| 3 | 默认固定 | 同策略 1 | 未配置时的默认值 |

**语义切分失败时自动降级为固定切分。**

---

## 三、语义切分完整 Pipeline

```
文档解析 (ETL4LM/LibreOffice/TextLoader)
  ↓
MD 格式统一输出 → List[Document]
  ↓
┌─────────────────────────────────────────────────┐
│  Table-Aware 预隔离                              │
│  _is_table_document(doc) → 表格/文本分流         │
│  表格文档 → _split_table_documents() 整表保留    │
│  文本文档 → 进入语义切分流水线                   │
└─────────────────────────────────────────────────┘
  ↓
┌─────────────────────────────────────────────────┐
│  第1步：句子切分                                  │
│  HanLP (PKU_NAME) → List[Tuple[text, start, end]]│
│  失败 → Regex 降级：r'(?<=[。！？!?;;])'         │
└─────────────────────────────────────────────────┘
  ↓
┌─────────────────────────────────────────────────┐
│  第2步：表格句子打包                              │
│  _pack_table_sentences() → 相邻 |...| 行合并为    │
│  超级句子，防止表格被切散                         │
└─────────────────────────────────────────────────┘
  ↓
┌─────────────────────────────────────────────────┐
│  第3步：Embedding 向量化                          │
│  _compute_embeddings() → 按 embedding_batch_size  │
│  (默认 100) 批量调用 Embeddings.embed_documents()  │
└─────────────────────────────────────────────────┘
  ↓
┌─────────────────────────────────────────────────┐
│  第4步：相邻相似度计算                            │
│  _similarity() → 余弦相似度 (向量点积)            │
│  similarities[i] = sim(emb[i], emb[i+1])        │
└─────────────────────────────────────────────────┘
  ↓
┌─────────────────────────────────────────────────┐
│  第5步：阈值切分 + 尺寸约束                       │
│  _merge_sentences():                             │
│    - sim < threshold (默认 0.8) → 断点           │
│    - _enforce_max_size() → 不超过 max_chunk_size  │
│    - _enforce_min_size() → 不小于 min_chunk_size  │
└─────────────────────────────────────────────────┘
  ↓
┌─────────────────────────────────────────────────┐
│  第6步：文档重建                                  │
│  _create_documents() → 合并文本 + 深拷贝元数据    │
│  保留 source_start/source_end / chunk_bboxes     │
│  chunk_type 内容检测：MD 表格 → "Table"           │
└─────────────────────────────────────────────────┘
  ↓
┌─────────────────────────────────────────────────┐
│  第7步：Overlap 上下文注入                        │
│  _add_overlap_context() → 前一 chunk 尾部  │chunk_overlap 字符│
│  注入到后一 chunk 的 overlap_context 元数据中    │
└─────────────────────────────────────────────────┘
  ↓
List[Document] → read_chunk_text() → 向量化 → Milvus + ES 双写
```

---

## 四、核心函数逐一解析

### 4.1 调度入口：`_split_documents_by_strategy()`

```python
def _split_documents_by_strategy(
    invoke_user_id: int,
    documents: List[Document],
    separator: Optional[List[str]],
    separator_rule: Optional[List[str]],
    chunk_size: int,
    chunk_overlap: int,
    chunking_strategy: int,
    semantic_min_chunk_size: int = 100,
    semantic_max_chunk_size: int = 1200,
    semantic_chunk_overlap: int = 80,
    semantic_max_chars_per_request: int = 100000,
) -> tuple[List[Document], str]:
```

**核心逻辑（1003-1045 行）：**

1. **Table-aware 预处理**（1003-1011 行）
   - 遍历所有文档，通过 `_is_table_document(doc)` 判断
   - 表格文档走 `_split_table_documents()` → 整表作为单一 chunk
   - 文本文档进入语义切分

2. **策略路由**（1017-1045 行）
   ```python
   if chunking_strategy == 1:
       fixed_documents = fixed_splitter.split_documents(text_docs)
       return table_chunks + fixed_documents, ""
   
   elif chunking_strategy == 2:
       try:
           embeddings = _get_chunking_embedding_model(invoke_user_id)
           threshold = settings.get_knowledge().embedding_similarity_threshold
           embedding_splitter = EmbeddingChunkingStrategy(
               embeddings=embeddings,
               min_chunk_size=semantic_min_chunk_size,
               max_chunk_size=semantic_max_chunk_size,
               similarity_threshold=threshold,
               chunk_overlap=semantic_chunk_overlap,
           )
           return table_chunks + embedding_splitter.split_documents(text_docs), ""
       except Exception as exc:
           # ⚠️ 失败降级
           warning = f"语义切分失败，已降级为固定切分：{str(exc)}"
           return table_chunks + fixed_splitter.split_documents(text_docs), warning
   ```

### 4.2 表格检测：`_is_table_document()`

```python
def _is_table_document(doc: Document) -> bool:
    # ① 元数据检测
    if doc.metadata.get("table_name"):
        return True
    types = doc.metadata.get("types")
    if types and isinstance(types, (list, tuple)) and len(types) > 0:
        from collections import Counter
        most_common = Counter(types).most_common(1)
        if most_common and most_common[0][0] == "Table":
            return True
    # ② 内容级检测（针对无元数据的 MD 表格）
    content = doc.page_content or ""
    if re.search(r'^\|[\s:]*-{3,}[\s:]*\|', content, re.MULTILINE):
        table_row_count = len(re.findall(r'^\|.*\|', content, re.MULTILINE))
        if table_row_count >= 3:
            return True
    return False
```

**三层检测机制：**
1. `table_name` 元数据 → Excel 解析时设置
2. `types` 元数据多数投票 → ETL4LM 版面分析时设置
3. 内容级正则检测 → 兜底检测无元数据的 MD 表格

### 4.3 句子切分：`_split_sentences()`

**首选：HanLP 切分**
```python
def _split_sentences_hanlp(self, tokenizer, text: str) -> List[Tuple[str, int, int]]:
    raw_sentences = tokenizer(text)  # HanLP PKU_NAME 模型
    sentences = []
    cursor = 0
    for sent_text in raw_sentences:
        pos = text.find(sent_text, cursor)  # 定位原始位置
        if pos == -1:
            # 白空格归一化后重试
            normalized = re.sub(r'\s+', '', sent_text)
            ...
        sentences.append((sent_text, pos, pos + len(sent_text) - 1))
        cursor = pos + len(sent_text)
    return sentences
```
返回格式：`List[Tuple[句子文本, 起始位置, 结束位置]]`

**降级：Regex 切分**
```python
def _split_sentences_fallback(self, text: str) -> List[Tuple[str, int, int]]:
    parts = re.split(r'(?<=[。！？!?；;])(?=\s*[^\s])', text)
    # 在中文句号/叹号/问号/分号 或英文 !?; 后切分
```

### 4.4 表格句子打包：`_pack_table_sentences()`

**为什么需要？** HanLP 按句子切分会把表格的每行当成独立句子。如果不打包，Embedding 相似度计算时表格行之间相似度低，会被错误切分。

```python
def _pack_table_sentences(
    sentences: List[Tuple[str, int, int]],
) -> List[Tuple[str, int, int]]:
    """将相邻的 Markdown 表格行打包为超级句子"""
    # ① 分类：每行是表格行还是普通文本
    for i, (text, _, _) in enumerate(sentences):
        if re.match(r'^\|[\s:]*-{3,}[\s:]*\|$', stripped):
            has_separator[i] = True  # |---|---| 分隔线
            is_table_row[i] = True
        elif re.match(r'^\|.+\|$', stripped):
            is_table_row[i] = True   # |col1|col2| 数据行
        else:
            is_table_row[i] = False  # 普通文本

    # ② 扫描：连续表格行 + 有分隔线 → 打包
    while i < len(sentences):
        if is_table_row[i]:
            j = i
            while j + 1 < len(sentences) and is_table_row[j + 1]:
                j += 1
            if sep_found and (j - i + 1) >= 2:
                combined = "".join(sentences[k][0] for k in range(i, j + 1))
                result.append((combined, sentences[i][1], sentences[j][2]))
                i = j + 1
                continue
```

打包后的超级句子作为一个原子单元参与相似度计算，不会被拆分。

### 4.5 Embedding 向量化：`_compute_embeddings()`

```python
def _compute_embeddings(self, sentences: List[str]) -> List[List[float]]:
    all_embeddings = []
    for i in range(0, len(sentences), self.embedding_batch_size):
        batch = sentences[i:i + self.embedding_batch_size]
        all_embeddings.extend(self.embeddings.embed_documents(batch))
    return all_embeddings
```
- 批量处理，每次 `embedding_batch_size=100` 条
- 调用知识库配置的 Embedding 模型（`embedding_model_id`）

### 4.6 相似度计算：`_similarity()`

```python
@staticmethod
def _similarity(vec_a: List[float], vec_b: List[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    return sum(a * b for a, b in zip(vec_a, vec_b))
```

**注意**：这里用的是**向量点积**而非余弦相似度。假设输入向量已经过 L2 归一化，点积 ≈ 余弦相似度。

### 4.7 阈值切分 + 尺寸约束：`_merge_sentences()`

```python
def _merge_sentences(
    self,
    sentences: List[Tuple[str, int, int]],
    similarities: List[float],
) -> List[List[Tuple[str, int, int]]]:
    # ① 基于阈值的断点检测
    breakpoints = [0]
    for i, sim in enumerate(similarities):
        if sim < self.similarity_threshold:  # 默认 0.8
            breakpoints.append(i + 1)
    breakpoints.append(len(sentences))

    # ② 按断点分组
    groups = []
    for b in range(len(breakpoints) - 1):
        start = breakpoints[b]
        end = breakpoints[b + 1]
        if start < end:
            groups.append(sentences[start:end])

    # ③ 最大尺寸约束
    groups = self._enforce_max_size(groups)
    # ④ 最小尺寸约束
    groups = self._enforce_min_size(groups)
    return groups
```

**最大尺寸约束 `_enforce_max_size()`：**
- 检查每个组文本总长度
- 超过 `max_chunk_size`（默认 1200）→ 逐个句子拆分到下一组

**最小尺寸约束 `_enforce_min_size()`：**
- 检查每个组文本总长度
- 不足 `min_chunk_size`（默认 100）→ 与前一组合并
- 最后一组不足 → 合并到倒数第二组

### 4.8 文档重建：`_create_documents()`

```python
def _create_documents(
    self,
    source_doc: Document,
    sentence_groups: List[List[Tuple[str, int, int]]],
) -> List[Document]:
    documents = []
    for group in sentence_groups:
        text = "".join(s[0] for s in group).strip()
        start = group[0][1]
        end = group[-1][2] + 1
        
        metadata = copy.deepcopy(source_doc.metadata)
        metadata["source_start"] = start
        metadata["source_end"] = end
        metadata["chunk_type"] = "text"
        self._map_bbox_metadata(metadata, source_doc.metadata, start, end)
        
        # 内容检测：如果 chunk 内包含 MD 表格分隔线 → 标记为 Table
        if metadata["chunk_type"] == "text" and re.search(
            r'^\|[\s:]*-{3,}[\s:]*\|', text, re.MULTILINE
        ):
            metadata["chunk_type"] = "Table"
        
        documents.append(Document(page_content=text, metadata=metadata))
    return documents
```

### 4.9 Overlap 上下文注入：`_add_overlap_context()`

```python
def _add_overlap_context(self, documents: List[Document]) -> List[Document]:
    if self.chunk_overlap <= 0 or len(documents) < 2:
        return documents
    
    result = []
    for i, doc in enumerate(documents):
        if i > 0:
            prev_text = result[-1].page_content
            overlap_text = prev_text[-self.chunk_overlap:].strip()
            if overlap_text:
                metadata = copy.deepcopy(doc.metadata)
                metadata["overlap_context"] = overlap_text
                result.append(Document(page_content=doc.page_content, metadata=metadata))
                continue
        result.append(doc)
    return result
```

**注入方式**：将前一 chunk 的最后 `chunk_overlap`（默认 80）个字符，注入到后一 chunk 的 `overlap_context` 元数据中。注意：这里不是追加到 chunk 正文，而是作为元数据字段保存。

### 4.10 元数据映射：`_map_bbox_metadata()`

```python
def _map_bbox_metadata(self, metadata: dict, source_metadata: dict, start: int, end: int):
    indexes = source_metadata.get("indexes", [])
    bboxes = source_metadata.get("bboxes", [])
    pages = source_metadata.get("pages", [])
    types = source_metadata.get("types", [])
    
    if indexes and bboxes and start >= 0:
        searcher = IntervalSearch(indexes)
        norm_inter = searcher.find([start, end])
        chunk_bboxes = []
        for i in range(norm_inter[0], norm_inter[1] + 1):
            item = {"bbox": bboxes[i]}
            if pages and i < len(pages):
                item["page"] = pages[i]
            chunk_bboxes.append(item)
        metadata["chunk_bboxes"] = chunk_bboxes
        
        # 根据 types 多数投票决定 chunk_type
        if types:
            type_counts = Counter(types[i] for i in range(...))
            if type_counts:
                metadata["chunk_type"] = type_counts.most_common(1)[0][0]
```

使用 `IntervalSearch` 将 chunk 的文本位置映射回原始文档的 bbox 坐标。

---

## 五、核心参数一览

| 参数 | 默认值 | 说明 | 配置文件 |
|------|--------|------|----------|
| `similarity_threshold` | 0.8 | 相似度阈值，低于此值断句 | `knowledge.embedding_similarity_threshold` |
| `min_chunk_size` | 100 | 最小 chunk 字符数 | `semantic_min_chunk_size` |
| `max_chunk_size` | 1200 | 最大 chunk 字符数 | `semantic_max_chunk_size` |
| `chunk_overlap` | 80 | 重叠字符数 | `semantic_chunk_overlap` |
| `embedding_batch_size` | 100 | 向量化批量大小 | 硬编码 |
| `semantic_max_chars_per_request` | 100000 | 单次请求最大字符数 | `semantic_max_chars_per_request` |

---

## 六、关键设计决策与注意事项

### 6.1 表格完整性保护
系统设计了三层保护：
1. **表格文档级隔离**：`_is_table_document()` + `_split_table_documents()`
2. **表格句子级打包**：`_pack_table_sentences()` → 相邻表格行合并为超级句子
3. **内容级兜底检测**：`_create_documents()` 中用正则检测 chunk 内是否含表格

### 6.2 降级机制
- **HanLP → Regex**：HanLP 加载失败时使用正则降级
- **语义切分 → 固定切分**：整个 Embedding 流程失败时降级为策略 1

### 6.3 潜在问题
1. **相似度计算用点积**：需要确保输入向量已 L2 归一化，否则不同长度的向量点积不可比
2. **表格行打包仅检测连续行**：如果表格中间被空行或文本打断，打包会失效
3. **Overlap 仅注入元数据**：当前实现不将 overlap 追加到 chunk 正文，可能影响检索召回
4. **无元数据表格仍可能被切分**：如果表格少于 3 行或缺少 `|---|` 分隔线，无法通过 `_is_table_document()` 检测

---

## 七、时序图

```
用户上传文档
    │
    ▼
read_chunk_text()
    │── 文件解析 → List[Document]
    │── LLM 提取标题/摘要
    │
    ▼
_split_documents_by_strategy()
    │── _is_table_document() → 分流
    │   ├── 表格 → _split_table_documents() → 整表 chunk
    │   └── 文本 → EmbeddingChunkingStrategy
    │               │
    │               ├── _split_sentences() → HanLP
    │               ├── _pack_table_sentences()
    │               ├── _compute_embeddings() → 批量向量化
    │               ├── 相邻相似度计算
    │               ├── _merge_sentences() → 阈值切分
    │               │   ├── _enforce_max_size()
    │               │   └── _enforce_min_size()
    │               ├── _create_documents() → 重建 Document
    │               └── _add_overlap_context()
    │
    ▼
元数据封装 → 向量化 → Milvus + ES 双写
```

---

*分析时间：2026-05-10*
*源码版本：bi-sheng-master*
