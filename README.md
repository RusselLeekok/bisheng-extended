# BISHENG 二次开发版本

本仓库基于官方开源项目 [dataelement/bisheng](https://github.com/dataelement/bisheng) 进行二次开发和能力增强，主要面向企业内部的工作流编排、知识库/RAG、API 开放调用、文档解析和系统运维场景。

官方项目介绍、许可证、社区和完整产品背景请参考官方仓库：

- GitHub: https://github.com/dataelement/bisheng

## 二次开发升级点

1. **工作流编排增强**：新增并增强“调用工作流”“文件解析”“问题分类器”“变量赋值”“自定义 API 工具”等节点；工作流编辑器补充节点配置面板、自动布局、批量导入导出、图片导出、工作流锁定、工作流共享等能力。
2. **工作流对外调用升级**：新增 `workflow_code` / 流程编码调用方式，同时兼容 `workflow_id`；开放接口增加调用校验、调用记录、API 调用细节和资源级授权。
3. **API Key 管理体系**：增加 API Key 增删改查、资源绑定、过期/禁用校验、`X-API-Key` 与 Bearer Token 兼容、调用历史和系统管理页面。
4. **知识库与 RAG 增强**：新增语义分割、结构化切分、LLM 语义微调、多查询检索、查询重写、召回 chunk 去重、迭代查询、可配置召回参数、QA 召回内容参数，以及检索过程和思考过程展示。
5. **知识库文件管理升级**：新增知识库多级目录、个人知识库目录化、文件标签、批量下载、递归批量打标签、知识库文件下载，并修复标签刷新和个人知识库删除状态等问题。
6. **MinerU 与文档解析增强**：集成并扩展 MinerU 支持，适配更多文件类型；补充表格注解提取、解析失败重试、文档解析图片地址修复、PPT 上传修复和独立文件解析节点。
7. **联网搜索与工具调用融合**：联网搜索改造为 tool calling 调用方式，支持知识库检索和联网搜索并存，并对搜索/检索结果进行结构化存储和过程展示。
8. **模型与上下文能力增强**：适配 128K 上下文，引入 Qwen3 tokenizer 上下文计算，优化上下文缓存，支持模型节点结构化输出、URL 视觉读取、深度思考开关和推理内容展示。
9. **前端体验与国际化**：补充知识库、API 管理、面板、工作流、工具等页面的多语言文案；优化节点样式、loading 图标、列表模式、聊天展示和浅色模式显示问题。
10. **稳定性与部署优化**：增加 API Worker 进程回收、Workflow Redis 持久化、MinIO 配置归一化、图片缓存容量控制、生成文件编码修复、一键部署支持、Docker/Nginx 配置调整、数据库迁移和测试用例。

## 启动方式

### Docker 启动

进入 `docker` 目录后启动：

```bash
cd docker
docker compose -f docker-compose.yml -p bisheng up -d
```

启动完成后，浏览器访问：

```text
http://服务器IP:3001
```

首次注册的用户默认为系统管理员。

### 前端本地启动

```bash
cd src/frontend/platform
npm install
npm run start
```

### 后端本地启动

后端本地启动前，需要先准备 MySQL、Redis、MinIO、Milvus、Elasticsearch、OnlyOffice 等依赖服务，并按实际环境调整配置文件。

```bash
cd src/backend
uv sync
uv run python -m bisheng.main
```

如果本地未使用 `uv`，请按项目 Python 环境和依赖管理方式安装依赖后启动后端服务。
