import axios from "../request";

export type ApiKeyResource = {
  resource_type: "assistant" | "workflow";
  resource_id: string;
  resource_name?: string;
};

export type ApiKeyResourceOption = {
  id: string;
  name: string;
  user_id?: number;
  user_name?: string;
  resource_type: "assistant" | "workflow";
  status?: number;
};

type AppListItem = {
  id: string;
  name: string;
  user_id?: number;
  user_name?: string;
  status?: number;
};

export type ApiKey = {
  id: string;
  name: string;
  api_key: string;
  status: number;
  description?: string;
  expire_time?: string;
  last_used_time?: string;
  created_by?: number;
  updated_by?: number;
  create_time?: string;
  update_time?: string;
  resources?: ApiKeyResource[];
};

export type ApiInvokeRecord = {
  chat_id: string;
  flow_id: string;
  flow_name: string;
  flow_type: number;
  source: "api";
  api_key_id?: string;
  api_key_name?: string;
  latest_message?: any;
  create_time?: string;
  update_time?: string;
};

export type ApiDashboardStats = {
  api_key: {
    total: number;
    enabled: number;
  };
  api_invoke: {
    total: number;
    trend: Array<{
      date: string;
      count: number;
    }>;
  };
};

export function getApiKeysApi({ name = "", page, pageSize }) {
  return axios.get("/api/v1/api_key/list", {
    params: {
      name,
      page_num: page,
      page_size: pageSize,
    },
  });
}

export function getApiDashboardStatsApi({
  start_time,
  end_time,
  granularity = "month",
}: {
  start_time?: string;
  end_time?: string;
  granularity?: "day" | "month";
}): Promise<ApiDashboardStats> {
  return axios.get("/api/v1/api_key/stats/dashboard", {
    params: {
      start_time,
      end_time,
      granularity,
    },
  });
}

export function getApiKeyInvokeStatsApi({
  api_key_id,
  start_time,
  end_time,
}: {
  api_key_id?: string;
  start_time?: string;
  end_time?: string;
}): Promise<any> {
  return axios.get("/api/v1/api_key/stats/invoke", {
    params: {
      api_key_id,
      start_time,
      end_time,
    },
  });
}

export function getApiInvokeRecordsApi({
  api_key_id,
  api_key_name,
  resource_type,
  flow_id,
  flow_name,
  start_time,
  end_time,
  page,
  pageSize,
}: {
  api_key_id?: string;
  api_key_name?: string;
  resource_type?: "assistant" | "workflow";
  flow_id?: string;
  flow_name?: string;
  start_time?: string;
  end_time?: string;
  page: number;
  pageSize: number;
}) {
  return axios.get("/api/v1/api_key/invoke/list", {
    params: {
      api_key_id,
      api_key_name,
      resource_type,
      flow_id,
      flow_name,
      start_time,
      end_time,
      page_num: page,
      page_size: pageSize,
    },
  });
}

export function getApiInvokeHistoryApi({
  chat_id,
  flow_id,
  page_size = 200,
}: {
  chat_id: string;
  flow_id?: string;
  page_size?: number;
}) {
  return axios.get("/api/v1/api_key/invoke/history", {
    params: {
      chat_id,
      flow_id,
      page_size,
    },
  });
}

export async function getApiKeyResourcesApi(): Promise<{
  data: ApiKeyResourceOption[];
  total: number;
}> {
  const pageParams = {
    page_num: 1,
    page_size: 10000,
    status: 2,
    managed: true,
  };

  const [assistantRes, workflowRes] = await Promise.all([
    axios.get("/api/v1/workflow/list", {
      params: {
        ...pageParams,
        flow_type: 5,
      },
    }),
    axios.get("/api/v1/workflow/list", {
      params: {
        ...pageParams,
        flow_type: 10,
      },
    }),
  ]);

  const assistants = ((assistantRes?.data || []) as AppListItem[]).map((item) => ({
    id: item.id,
    name: item.name,
    user_id: item.user_id,
    user_name: item.user_name,
    status: item.status,
    resource_type: "assistant" as const,
  }));

  const workflows = ((workflowRes?.data || []) as AppListItem[]).map((item) => ({
    id: item.id,
    name: item.name,
    user_id: item.user_id,
    user_name: item.user_name,
    status: item.status,
    resource_type: "workflow" as const,
  }));

  const data = [...assistants, ...workflows];
  return {
    data,
    total: data.length,
  };
}

export function createApiKeyApi(data: {
  name: string;
  description?: string;
  expire_time?: string;
  resources?: ApiKeyResource[];
}) {
  return axios.post("/api/v1/api_key/create", data);
}

export function updateApiKeyApi(
  id: string,
  data: {
    name?: string;
    description?: string;
    expire_time?: string;
    status?: number;
    resources?: ApiKeyResource[];
  }
) {
  return axios.patch(`/api/v1/api_key/${id}`, data);
}

export function deleteApiKeyApi(id: string) {
  return axios.delete(`/api/v1/api_key/${id}`);
}

export function enableApiKeyApi(id: string) {
  return axios.post(`/api/v1/api_key/${id}/enable`);
}

export function disableApiKeyApi(id: string) {
  return axios.post(`/api/v1/api_key/${id}/disable`);
}

export function resetApiKeyApi(id: string) {
  return axios.post(`/api/v1/api_key/${id}/reset`);
}
