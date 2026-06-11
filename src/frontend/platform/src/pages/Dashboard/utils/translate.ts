import type { TFunction } from "i18next"

const BUILTIN_DASHBOARD_LABEL_KEY_MAP: Record<string, string> = {
    "统计看板": "defaultDashboardTitle",
    "总用户数": "total_user_count",
    "新增用户数": "new_user_count",
    "总应用数": "total_app_count",
    "新增应用数": "new_app_count",
    "总文档知识库数": "total_document_knowledge_base_count",
    "总QA知识库数": "total_qa_knowledge_base_count",
    "总知识库数": "total_knowledge_base_count",
    "点赞次数": "like_count",
    "点踩次数": "dislike_count",
    "API数": "api_total_metric",
    "API 数据": "api_data",
    "API 调用数据": "api_invoke_data",
    "API总数": "api_total_count",
    "启用API数": "api_enabled_count",
    "API数量": "api_count",
    "API调用次数": "api_invoke_count",
    "API密钥调用统计": "api_key_invoke_stats",
    "调用次数": "api_key_invoke_count",
    "返回": "back",
    "API Key": "api_key"
}

export const translateDashboardLabel = (label: string | undefined, t: TFunction): string => {
    if (!label) return ""

    const translatePart = (part: string) => {
        const key = BUILTIN_DASHBOARD_LABEL_KEY_MAP[part.trim()]
        return key ? t(key) : part
    }

    return label.split("\n").map(translatePart).join("\n")
}
