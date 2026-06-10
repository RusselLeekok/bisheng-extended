import { generateUUID } from "@/components/bs-ui/utils";

// 历史版本工作流转换脚本
export const flowVersionCompatible = (flow) => {
    flow.nodes.forEach((node) => {

        switch (node.data.type) {
            case 'start': comptibleStart(node.data); break;
            case 'input': comptibleInput(node.data); break;
            case 'agent': comptibleAgent(node.data); break;
            case 'output': comptibleOutput(node.data); break;
            case 'llm': comptibleLLM(node.data); break;
            case 'qa_retriever': comptibleQARetriever(node.data); break;
            case 'rag': comptibleRag(node.data); break;
            case 'knowledge_retriever': comptibleKnowledgeRetriever(node.data); break;
            case 'question_classifier': comptibleQuestionClassifier(node.data); break;
            case 'file_parse': comptibleFileParse(node.data); break;
        }
    })
    return flow
}

const comptibleFileParse = (node) => {
    if (!node.v) {
        node.v = 1;
    }
    if (node.v == 1) {
        const inputGroup = node.group_params?.[0];
        const parseConfigExists = inputGroup?.params?.some(p => p.key === 'parse_config');
        if (inputGroup && !parseConfigExists) {
            const fileContentSizeIndex = inputGroup.params.findIndex(p => p.key === 'file_content_size');
            const parseConfigParam = {
                key: "parse_config",
                label: "true",
                type: "file_parse_config",
                value: {
                    timeout: 60,
                    retry_on_failure: true,
                    max_retries: 1,
                    retry_interval: 1000,
                    error_handling: "none",
                    return_content_list: "global",
                    return_format: "parsed",
                },
            };
            inputGroup.params.splice(fileContentSizeIndex + 1, 0, parseConfigParam);
        }
        node.v = 2;
    }
    const parseConfig = node.group_params?.[0]?.params?.find(p => p.key === 'parse_config');
    if (parseConfig?.value && parseConfig.value.error_handling === undefined) {
        parseConfig.value.error_handling = "none";
    }
    if (parseConfig?.value && parseConfig.value.parse_method !== undefined) {
        delete parseConfig.value.parse_method;
    }
    if (parseConfig?.value && parseConfig.value.return_content_list === undefined) {
        parseConfig.value.return_content_list = "global";
    }
    if (parseConfig?.value && parseConfig.value.return_format === undefined) {
        parseConfig.value.return_format = "parsed";
    }
    if (parseConfig?.value && parseConfig.value.return_format === "md_content") {
        parseConfig.value.return_format = "parsed";
    }
    if (parseConfig?.value && parseConfig.value.return_format === "middle_json") {
        parseConfig.value.return_format = "middle";
    }
    if (parseConfig?.value && parseConfig.value.return_format === "middle_json.pdf_info") {
        parseConfig.value.return_format = "middle";
    }
}

const comptibleQuestionClassifier = (node) => {
    const outputGroup = node.group_params?.find(group =>
        group.params?.some(param => param.key === 'output')
    );
    const outputParam = outputGroup?.params?.find(param => param.key === 'output');
    if (outputParam && !outputParam.global) {
        outputParam.global = "code:value.map(el => ({ label: el.label, value: el.key }))";
    }
}

const comptibleQARetriever = (node) => {
    if (!node.v) {
        node.v = 1;
    }
    const retrievalGroup = node.group_params[0];
    const topKParamExists = retrievalGroup.params.find(p => p.key === 'top_k');
    if (!topKParamExists) {
        const scoreIndex = retrievalGroup.params.findIndex(p => p.key === 'score');
        const topKParam = {
            key: "top_k",
            label: "true",
            type: "number",
            value: 1,
            min: 1,
            max: 16384,
            help: "true"
        };
        retrievalGroup.params.splice(scoreIndex + 1, 0, topKParam);
    } else {
        topKParamExists.max = 16384;
    }
    if (node.v == 1) {
        node.v = 2;
    }
    const advancedRetrievalExists = retrievalGroup.params.some(p => p.key === 'advanced_retrieval_switch');
    if (!advancedRetrievalExists) {
        const topKIndex = retrievalGroup.params.findIndex(p => p.key === 'top_k');
        const advancedRetrievalParam = {
            key: "advanced_retrieval_switch",
            label: "true",
            type: "qa_rerank_switch",
            value: {
                rerank_flag: false,
                rerank_model: ""
            },
            help: "true"
        };
        retrievalGroup.params.splice(topKIndex + 1, 0, advancedRetrievalParam);
    }
    if (node.v == 2) {
        node.v = 3;
    }
}

const comptibleRag = (node) => {
    if (!node.v) {
        node.v = 1
    }
    if (node.v == 1) {
        const knowledgeGroup = node.group_params[0];
        // 先读取旧参数值，再进行移除，避免丢失数据
        const oldUserAuthParam = knowledgeGroup.params.find(p => p.key === 'user_auth');
        const oldMaxChunkSizeParam = knowledgeGroup.params.find(p => p.key === 'max_chunk_size');

        // 移除旧的拆散参数
        knowledgeGroup.params = knowledgeGroup.params.filter(param =>
            !['user_auth', 'max_chunk_size'].includes(param.key)
        );

        const knowledgeIndex = knowledgeGroup.params.findIndex(p => p.key === 'knowledge');
        // 添加元数据过滤参数
        const metadataFilterParam = {
            key: "metadata_filter",
            label: "true",
            type: "metadata_filter",
            value: {},
        };
        knowledgeGroup.params.splice(knowledgeIndex + 1, 0, metadataFilterParam);

        // 构造高级检索配置参数
        const advancedParam = {
            key: "advanced_retrieval_switch",
            label: "true",
            type: "search_switch",
            value: {
                keyword_weight: 0.5,
                vector_weight: 0.5,
                user_auth: false,
                search_switch: true,
                rerank_flag: false,
                rerank_model: "",
                rrf_top_k: 100,
                max_chunk_size: 20000,
            }
        };
        // 从 v1 的 user_auth 与 max_chunk_size 继承值到新参数
        if (oldUserAuthParam) {
            advancedParam.value.user_auth = oldUserAuthParam.value;
        }
        if (oldMaxChunkSizeParam) {
            advancedParam.value.max_chunk_size = oldMaxChunkSizeParam.value;
        }
        knowledgeGroup.params.splice(knowledgeIndex + 2, 0, advancedParam);

        node.v = 2;
    }
    if (node.v == 2) {
        const knowledgeGroup = node.group_params[0];
        const metadataFilterExists = knowledgeGroup.params.some(p => p.key === 'metadata_filter');
        if (!metadataFilterExists) {
            const knowledgeIndex = knowledgeGroup.params.findIndex(p => p.key === 'knowledge');
            const metadataFilterParam = {
                key: "metadata_filter",
                label: "true",
                type: "metadata_filter",
                value: {},
            };
            knowledgeGroup.params.splice(knowledgeIndex + 1, 0, metadataFilterParam);
        }
        node.v = 3;
    }
    if (node.v == 3) {
        ensureAdvancedRetrievalRrfTopK(node);
        node.v = 4;
    }
}

const comptibleKnowledgeRetriever = (node) => {
    // 初始化版本（无v字段视为v1）
    if (!node.v) {
        node.v = 1;
    }

    // v1 → v2：确保元数据过滤参数存在
    if (node.v == 1) {
        const knowledgeGroup = node.group_params[0];
        // 检查metadata_filter参数是否缺失
        const metadataFilterExists = knowledgeGroup.params.some(p => p.key === 'metadata_filter');

        if (!metadataFilterExists) {
            // 找到knowledge参数的位置，在其后插入元数据过滤参数
            const knowledgeIndex = knowledgeGroup.params.findIndex(p => p.key === 'knowledge');
            const metadataFilterParam = {
                key: "metadata_filter",
                label: "true",
                type: "metadata_filter",
                value: {},
            };
            knowledgeGroup.params.splice(knowledgeIndex + 1, 0, metadataFilterParam);
        }

        // 升级版本号为v2
        node.v = 2;
    }
    if (node.v == 2) {
        ensureAdvancedRetrievalRrfTopK(node);
        node.v = 3;
    }
};

const ensureAdvancedRetrievalRrfTopK = (node) => {
    const knowledgeGroup = node.group_params[0];
    const advancedParam = knowledgeGroup.params.find(p => p.key === 'advanced_retrieval_switch');
    if (advancedParam && advancedParam.value && advancedParam.value.rrf_top_k === undefined) {
        advancedParam.value.rrf_top_k = 100;
    }
};


const comptibleStart = (node) => {
    if (!node.v) {
        node.group_params[1].params[2].global = 'item:input_list'
        node.group_params[1].params[2].value = node.group_params[1].params[2].value.map((item) => ({
            key: generateUUID(6),
            value: item
        }))
        // TODO 历史使用过的预知问题变量替换

        node.v = 1
    }
    if (node.v == 1) {
        node.group_params[1].params.unshift({
            "key": "user_info",
            "global": "key",
            "label": "true",
            "type": "var",
            "value": "",
        })

        node.v = 2
    }
    if (node.v == 2) {
        node.group_params[1].params.push({
            "key": "custom_variables",
            "label": "true",
            "global": "item:input_list",
            "type": "global_var",
            "value": [],
            "help": "true"
        })
        node.v = 3
    }
}


const comptibleInput = (node) => {
    // 0 => 1
    if (!node.v) {
        node.tab.value = node.tab.value === 'form' ? 'form_input' : 'dialog_input'
        node.tab.options[0].key = 'dialog_input'
        node.tab.options[1].key = 'form_input'
        node.group_params[0].params[0].tab = 'dialog_input'
        node.group_params[0].params[1].tab = 'form_input'

        node.group_params[0].params[1].global = 'item:form_input'

        let i = 0
        node.group_params[0].params[1].value = node.group_params[0].params[1].value.map((item) => {
            if (item.type === 'file') {
                i++
                return {
                    ...item,
                    file_content: 'file_content' + i,
                    file_path: 'file_path' + i,
                    multiple: item.multi
                }
            }
            return item
        })

        node.v = 1
    }
    // 1 => 2
    if (node.v == 1) {
        node.group_params[0].params.push({
            key: "dialog_files_content",
            global: "key",
            label: "true",
            type: "var",
            tab: "dialog_input"
        })

        node.group_params[0].params.push({
            key: "dialog_files_content_size",
            label: "true",
            type: "char_number",
            min: 0,
            value: 15000,
            tab: "dialog_input"
        })

        node.group_params[0].params.push({
            key: "dialog_file_accept",
            label: "true",
            type: "select_fileaccept",
            value: "all",
            tab: "dialog_input"
        })

        node.group_params[0].params.push({
            key: "dialog_image_files",
            global: "key",
            label: "true",
            type: "var",
            tab: "dialog_input",
            help: "true"
        })

        // 兼容文件类型
        const formInput = node.group_params[0].params.find(item => item.key === 'form_input')
        formInput.value = formInput.value.map((item, index) => {
            if (item.type === 'file') {
                item.file_type = 'all'
                item.file_content_size = 15000
                item.image_file = 'image_file' + (index || '')
                return item
            }
            return item
        })
        node.v = 2
    }
    // 2 => 3
    // if (node.v == 2) {
    //     // 1. 提取 v2 中的原始参数
    //     const oldParams = node.group_params[0].params;
    //     const findParam = (key) => oldParams.find(p => p.key === key);

    //     const userInput = findParam('user_input');
    //     const filesContent = findParam('dialog_files_content');
    //     const filesSize = findParam('dialog_files_content_size');
    //     const fileAccept = findParam('dialog_file_accept');
    //     const imageFiles = findParam('dialog_image_files');
    //     const formInput = findParam('form_input');
    //     formInput.value = []

    //     // 2. 重新构造 group_params 数组，确保顺序和 v3 一致
    //     node.group_params = [
    //         // group：接收文本
    //         {
    //             "name": "接收文本",
    //             "params": [userInput]
    //         },
    //         // group：文件配置 (inputfile)
    //         {
    //             "name": "",
    //             "groupKey": "inputfile",
    //             "params": [
    //                 {
    //                     "groupTitle": true,
    //                     "key": "user_input_file",
    //                     "tab": "dialog_input",
    //                     "value": true
    //                 },
    //                 {
    //                     "key": "file_parse_mode",
    //                     "type": "select_parsemode",
    //                     "tab": "dialog_input",
    //                     "value": "extract_text"
    //                 },
    //                 {
    //                     ...filesContent,
    //                     "global": "key" // v3 中变更为 var
    //                 },
    //                 filesSize,
    //                 fileAccept,
    //                 {
    //                     ...imageFiles,
    //                     "global": "key" // v3 中变更为 var
    //                 },
    //                 {
    //                     "key": "dialog_file_paths",
    //                     "global": "key",
    //                     "label": "true",
    //                     "type": "var",
    //                     "tab": "dialog_input",
    //                     "help": "true"
    //                 }
    //             ]
    //         },
    //         // group：推荐问题配置 (custom)
    //         {
    //             "name": "",
    //             "groupKey": "custom",
    //             "params": [
    //                 {
    //                     "groupTitle": true,
    //                     "key": "recommended_questions_flag",
    //                     "label": "true",
    //                     "hidden": "true",
    //                     "tab": "dialog_input",
    //                     "help": "true",
    //                     "value": false
    //                 },
    //                 {
    //                     "key": "recommended_llm",
    //                     "label": "true",
    //                     "type": "bisheng_model",
    //                     "tab": "dialog_input",
    //                     "value": "",
    //                     "placeholder": "true",
    //                     "required": true,
    //                 },
    //                 {
    //                     "key": "recommended_system_prompt",
    //                     "label": "true",
    //                     "tab": "dialog_input",
    //                     "type": "var_textarea",
    //                     "value": "true",
    //                     "required": true
    //                 },
    //                 {
    //                     "key": "recommended_history_num",
    //                     "label": "true",
    //                     "type": "slide",
    //                     "tab": "dialog_input",
    //                     "help": "true",
    //                     "scope": [1, 10],
    //                     "step": 1,
    //                     "value": 2
    //                 }
    //             ]
    //         },
    //         // group：表单输入
    //         {
    //             "name": "",
    //             "params": [formInput]
    //         }
    //     ];

    //     node.v = 3;
    // }
}


const comptibleAgent = (node) => {
    if (!node.v) {
        if (node.group_params[1].params[0].type === 'bisheng_model') {
            node.group_params[1].params[0].type = 'agent_model'
        }
        node.v = 1
    }

    if (node.v == 1) {
        node.group_params[2].params.push({
            key: "image_prompt",
            label: "true",
            type: "image_prompt",
            value: "",
            help: "true"
        })

        node.v = 2
    }
}


const comptibleOutput = (node) => {
    if (!node.v) {
        node.v = 1
    }
    if (node.v == 1) {
        node.group_params[0].params[0].key = 'message'
        node.group_params[0].params[0].global = 'key'

        node.v = 2
    }
}


const comptibleLLM = (node) => {
    if (!node.v) {
        node.v = 1
    }

    if (node.v == 1) {

        node.group_params[2].params.push({
            key: "image_prompt",
            label: "true",
            type: "image_prompt",
            value: [],
            help: "true"
        })

        node.v = 2
    }
    if (node.v == 2) {
        const outputGroup = node.group_params.find(group =>
            group.params.some(param => param.key === 'output_user' || param.key === 'output')
        );
        const hasOutputFormat = outputGroup?.params.some(param => param.key === 'output_format');
        if (outputGroup && !hasOutputFormat) {
            const outputUserIndex = outputGroup.params.findIndex(param => param.key === 'output_user');
            outputGroup.params.splice(outputUserIndex + 1, 0, {
                key: "output_format",
                label: "true",
                type: "select",
                value: "text",
                options: [
                    {
                        label: "true",
                        key: "text"
                    },
                    {
                        label: "true",
                        key: "list"
                    }
                ],
                help: "true"
            })
        }

        node.v = 3
    }
}
