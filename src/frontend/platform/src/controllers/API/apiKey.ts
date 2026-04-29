import axios from "../request";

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

export function createApiKeyApi(data: {
  name: string;
  description?: string;
  expire_time?: string;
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
