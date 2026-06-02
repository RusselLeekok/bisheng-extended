import axios from "../request";

export type Tenant = {
    id: number;
    tenant_code: string;
    tenant_name: string;
    status: "active" | "inactive" | string;
    create_time?: string;
    update_time?: string;
};

export type UserTenant = {
    user_id: number;
    user_name: string;
    tenant_id: number;
    is_default: number;
    status: "active" | "inactive" | string;
    last_access_time?: string | null;
    join_time?: string | null;
};

export type MyTenant = {
    tenant_id: number;
    tenant_code: string;
    tenant_name: string;
    tenant_status: string;
    is_default: number;
    status: string;
    last_access_time?: string | null;
    join_time?: string | null;
};

export async function getMyTenantsApi(): Promise<{ current_tenant_id: number; data: MyTenant[] }> {
    return await axios.get("/api/v1/tenant/mine");
}

export async function getCurrentTenantApi(): Promise<{ current_tenant_id: number; tenant: Tenant }> {
    return await axios.get("/api/v1/tenant/current");
}

export async function switchTenantApi(tenantId: number): Promise<{ tenant_id: number }> {
    return await axios.post("/api/v1/tenant/switch", { tenant_id: tenantId });
}

export async function getTenantsApi({
    keyword = "",
    page,
    pageSize,
}: {
    keyword?: string;
    page: number;
    pageSize: number;
}): Promise<{ data: Tenant[]; total: number }> {
    return await axios.get("/api/v1/tenant/list", {
        params: {
            keyword,
            page,
            limit: pageSize,
        },
    });
}

export async function createTenantApi(data: {
    tenant_code: string;
    tenant_name: string;
    status?: string;
}): Promise<Tenant> {
    return await axios.post("/api/v1/tenant/create", data);
}

export async function updateTenantApi(
    tenantId: number,
    data: { tenant_name?: string; status?: string }
): Promise<Tenant> {
    return await axios.patch(`/api/v1/tenant/${tenantId}`, data);
}

export async function getTenantUsersApi(tenantId: number): Promise<{ data: UserTenant[]; total: number }> {
    return await axios.get(`/api/v1/tenant/${tenantId}/users`);
}

export async function addTenantUsersApi(
    tenantId: number,
    userIds: number[],
    isDefault = 0
): Promise<{ data: UserTenant[]; total: number }> {
    return await axios.post(`/api/v1/tenant/${tenantId}/users`, {
        user_ids: userIds,
        is_default: isDefault,
    });
}

export async function removeTenantUserApi(tenantId: number, userId: number): Promise<{ removed: boolean }> {
    return await axios.delete(`/api/v1/tenant/${tenantId}/users/${userId}`);
}
