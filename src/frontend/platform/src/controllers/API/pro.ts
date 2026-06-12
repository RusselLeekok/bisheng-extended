import axios from "../request";

/**
 * 保存敏感词
 */
export const sensitiveSaveApi = async (data: any): Promise<any> => {
    const { id, type, isCheck, words, wordsType, autoReply } = data

    return await axios.post(`/api/sensitive/saveWords`, {
        resource_id: id,
        resource_type: type,
        is_check: isCheck,
        words,
        words_type: wordsType,
        auto_reply: autoReply
    });
};

/**
 * 获取敏感词配置
 */
export const getSensitiveApi = async (resourceId, resourceType): Promise<any> => {

    return await axios.get(`/api/sensitive/wordsDetail`, {
        params: {
            resourceId,
            resourceType
        }
    });
};

/**
 * 获取资源组流量
 */
export const getGroupFlowsApi = async (page: number, pageSize: number, resourceType: string, groupId: number, name: string): Promise<any> => {
    if (!groupId) return Promise.resolve({ data: [], total: 0 });
    const res = await axios.get(`/api/v1/group/get_group_resources`, {
        params: {
            name,
            page_num: page,
            page_size: pageSize,
            resource_type: resourceType,
            group_id: groupId
        }
    });
    return {
        ...res,
        data: (res.data || []).map((item) => ({ ...item, limit: item.limit || 0 })),
    };
};


// GET sso URL
export function getSSOurlApi() {
    // return Promise.resolve(url)
    return axios.get(`/api/oauth2/list`)
}

export async function getKeyApi() {
    return await axios.get('/api/getkey')
}

export async function ldapLoginApi(username:string, password:string) {
    return await axios.post('/api/oauth2/ldap', {
        username,
        password
    })
}
