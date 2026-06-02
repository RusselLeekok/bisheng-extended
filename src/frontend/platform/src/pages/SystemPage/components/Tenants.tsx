import { bsConfirm } from "@/components/bs-ui/alertDialog/useConfirm";
import { Button } from "@/components/bs-ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/bs-ui/dialog";
import { Input, SearchInput } from "@/components/bs-ui/input";
import { Label } from "@/components/bs-ui/label";
import AutoPagination from "@/components/bs-ui/pagination/autoPagination";
import {
    Table,
    TableBody,
    TableCell,
    TableFooter,
    TableHead,
    TableHeader,
    TableRow,
} from "@/components/bs-ui/table";
import { useToast } from "@/components/bs-ui/toast/use-toast";
import {
    addTenantUsersApi,
    createTenantApi,
    getTenantUsersApi,
    getTenantsApi,
    removeTenantUserApi,
    Tenant,
    updateTenantApi,
    UserTenant,
} from "@/controllers/API/tenant";
import { captureAndAlertRequestErrorHoc } from "@/controllers/request";
import { useTable } from "@/util/hook";
import { Plus, RefreshCw, UsersRound } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

const initForm = {
    tenant_code: "",
    tenant_name: "",
};

function formatTime(time?: string | null) {
    return time ? time.replace("T", " ") : "-";
}

function parseUserIds(value: string) {
    return value
        .split(/[,\s，]+/)
        .map((item) => Number(item.trim()))
        .filter((item) => Number.isInteger(item) && item > 0);
}

export default function Tenants() {
    const { message } = useToast();
    const { page, pageSize, data: tenants, total, setPage, search, reload } = useTable<Tenant>(
        { pageSize: 20 },
        (param) =>
            getTenantsApi({
                page: param.page,
                pageSize: param.pageSize,
                keyword: param.keyword,
            })
    );

    const [openCreate, setOpenCreate] = useState(false);
    const [form, setForm] = useState(initForm);
    const [editingTenant, setEditingTenant] = useState<Tenant | null>(null);
    const [selectedTenant, setSelectedTenant] = useState<Tenant | null>(null);
    const [tenantUsers, setTenantUsers] = useState<UserTenant[]>([]);
    const [userIds, setUserIds] = useState("");
    const [loadingUsers, setLoadingUsers] = useState(false);

    const selectedTenantId = selectedTenant?.id;
    const selectedTenantActive = selectedTenant?.status === "active";

    useEffect(() => {
        if (!tenants.length) {
            setSelectedTenant(null);
            return;
        }
        if (!selectedTenant || !tenants.some((tenant) => tenant.id === selectedTenant.id)) {
            setSelectedTenant(tenants[0]);
        }
    }, [tenants, selectedTenant]);

    useEffect(() => {
        if (!selectedTenantId) {
            setTenantUsers([]);
            return;
        }
        setLoadingUsers(true);
        captureAndAlertRequestErrorHoc(
            getTenantUsersApi(selectedTenantId)
                .then((res) => setTenantUsers(res.data || []))
                .finally(() => setLoadingUsers(false))
        );
    }, [selectedTenantId]);

    const handleCreate = () => {
        if (!form.tenant_code.trim() || !form.tenant_name.trim()) {
            return message({ title: "提示", description: "租户编码和租户名称不能为空", variant: "warning" });
        }
        captureAndAlertRequestErrorHoc(
            createTenantApi({
                tenant_code: form.tenant_code.trim(),
                tenant_name: form.tenant_name.trim(),
                status: "active",
            }).then(() => {
                setOpenCreate(false);
                setForm(initForm);
                reload();
                message({ title: "提示", description: "租户创建成功", variant: "success" });
            })
        );
    };

    const handleUpdateName = () => {
        if (!editingTenant?.tenant_name.trim()) {
            return message({ title: "提示", description: "租户名称不能为空", variant: "warning" });
        }
        captureAndAlertRequestErrorHoc(
            updateTenantApi(editingTenant.id, { tenant_name: editingTenant.tenant_name.trim() }).then((tenant) => {
                setEditingTenant(null);
                setSelectedTenant((current) => (current?.id === tenant.id ? tenant : current));
                reload();
                message({ title: "提示", description: "租户已更新", variant: "success" });
            })
        );
    };

    const handleStatus = (tenant: Tenant) => {
        const nextStatus = tenant.status === "active" ? "inactive" : "active";
        bsConfirm({
            title: "提示!",
            desc: nextStatus === "active" ? "确认启用该租户？" : "确认停用该租户？",
            okTxt: nextStatus === "active" ? "启用" : "停用",
            onOk(next) {
                captureAndAlertRequestErrorHoc(
                    updateTenantApi(tenant.id, { status: nextStatus }).then((updated) => {
                        setSelectedTenant((current) => (current?.id === updated.id ? updated : current));
                        reload();
                    })
                );
                next();
            },
        });
    };

    const handleAddUsers = () => {
        if (!selectedTenantId) return;
        const ids = parseUserIds(userIds);
        if (!ids.length) {
            return message({ title: "提示", description: "请输入有效用户 ID", variant: "warning" });
        }
        captureAndAlertRequestErrorHoc(
            addTenantUsersApi(selectedTenantId, ids).then((res) => {
                setTenantUsers(res.data || []);
                setUserIds("");
                return getTenantUsersApi(selectedTenantId).then((users) => setTenantUsers(users.data || []));
            })
        );
    };

    const handleRemoveUser = (user: UserTenant) => {
        if (!selectedTenantId) return;
        bsConfirm({
            title: "提示!",
            desc: `确认将用户 ${user.user_name || user.user_id} 移出该租户？`,
            okTxt: "移出",
            onOk(next) {
                captureAndAlertRequestErrorHoc(
                    removeTenantUserApi(selectedTenantId, user.user_id).then(() => {
                        setTenantUsers((users) =>
                            users.map((item) =>
                                item.user_id === user.user_id ? { ...item, status: "inactive" } : item
                            )
                        );
                    })
                );
                next();
            },
        });
    };

    const statusClassName = useMemo(
        () => ({
            active: "text-green-600",
            inactive: "text-gray-400",
        }),
        []
    );

    return (
        <div className="relative">
            <div className="grid h-[calc(100vh-128px)] grid-cols-[minmax(560px,1fr)_420px] gap-4 overflow-y-auto pb-10">
                <div className="min-w-0">
                    <div className="mb-4 flex justify-end gap-4">
                        <div className="w-[220px]">
                            <SearchInput placeholder="搜索租户名称" onChange={(e) => search(e.target.value)} />
                        </div>
                        <Button className="flex items-center gap-2" onClick={() => setOpenCreate(true)}>
                            <Plus className="h-4 w-4" />
                            <span>创建租户</span>
                        </Button>
                    </div>
                    <Table className="mb-[50px]">
                        <TableHeader>
                            <TableRow>
                                <TableHead className="w-[80px]">ID</TableHead>
                                <TableHead>租户名称</TableHead>
                                <TableHead>租户编码</TableHead>
                                <TableHead className="w-[110px]">状态</TableHead>
                                <TableHead className="w-[180px]">更新时间</TableHead>
                                <TableHead className="w-[170px] text-right">操作</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {tenants.map((tenant) => (
                                <TableRow
                                    key={tenant.id}
                                    className={selectedTenant?.id === tenant.id ? "bg-[#F5F7FB] dark:bg-gray-800" : ""}
                                    onClick={() => setSelectedTenant(tenant)}
                                >
                                    <TableCell>{tenant.id}</TableCell>
                                    <TableCell className="font-medium">{tenant.tenant_name}</TableCell>
                                    <TableCell>{tenant.tenant_code}</TableCell>
                                    <TableCell className={statusClassName[tenant.status] || ""}>
                                        {tenant.status === "active" ? "启用" : "停用"}
                                    </TableCell>
                                    <TableCell>{formatTime(tenant.update_time)}</TableCell>
                                    <TableCell className="text-right">
                                        <Button
                                            variant="link"
                                            className="px-0"
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                setEditingTenant(tenant);
                                            }}
                                        >
                                            编辑
                                        </Button>
                                        <Button
                                            variant="link"
                                            className={tenant.status === "active" ? "px-0 pl-4 text-red-500" : "px-0 pl-4 text-green-600"}
                                            disabled={tenant.id === 1 && tenant.status === "active"}
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                handleStatus(tenant);
                                            }}
                                        >
                                            {tenant.status === "active" ? "停用" : "启用"}
                                        </Button>
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                        <TableFooter>
                            {!tenants.length && (
                                <TableRow>
                                    <TableCell colSpan={6} className="text-center text-gray-400">
                                        暂无租户
                                    </TableCell>
                                </TableRow>
                            )}
                        </TableFooter>
                    </Table>
                </div>

                <div className="min-w-0 border-l border-[#e8e8e8] pl-4 dark:border-gray-700">
                    <div className="mb-4 flex h-8 items-center justify-between">
                        <div className="flex min-w-0 items-center gap-2">
                            <UsersRound className="h-4 w-4 shrink-0" />
                            <span className="truncate text-sm font-medium">
                                {selectedTenant ? `${selectedTenant.tenant_name} 成员` : "租户成员"}
                            </span>
                        </div>
                        <Button
                            variant="outline"
                            size="icon"
                            disabled={!selectedTenantId || loadingUsers}
                            onClick={() => selectedTenantId && getTenantUsersApi(selectedTenantId).then((res) => setTenantUsers(res.data || []))}
                        >
                            <RefreshCw className="h-4 w-4" />
                        </Button>
                    </div>
                    <div className="mb-4 flex gap-2">
                        <Input
                            value={userIds}
                            disabled={!selectedTenantId || !selectedTenantActive}
                            placeholder="输入用户 ID，逗号分隔"
                            onChange={(e) => setUserIds(e.target.value)}
                        />
                        <Button disabled={!selectedTenantId || !selectedTenantActive} onClick={handleAddUsers}>
                            添加
                        </Button>
                    </div>
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead className="w-[80px]">用户ID</TableHead>
                                <TableHead>用户名</TableHead>
                                <TableHead className="w-[90px]">状态</TableHead>
                                <TableHead className="w-[70px] text-right">操作</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {tenantUsers.map((user) => (
                                <TableRow key={`${user.tenant_id}-${user.user_id}`}>
                                    <TableCell>{user.user_id}</TableCell>
                                    <TableCell className="max-w-[140px] truncate">{user.user_name || "-"}</TableCell>
                                    <TableCell className={statusClassName[user.status] || ""}>
                                        {user.status === "active" ? "启用" : "停用"}
                                    </TableCell>
                                    <TableCell className="text-right">
                                        <Button
                                            variant="link"
                                            className="px-0 text-red-500"
                                            disabled={selectedTenantId === 1 || user.status !== "active"}
                                            onClick={() => handleRemoveUser(user)}
                                        >
                                            移出
                                        </Button>
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                        <TableFooter>
                            {!tenantUsers.length && (
                                <TableRow>
                                    <TableCell colSpan={4} className="text-center text-gray-400">
                                        暂无成员
                                    </TableCell>
                                </TableRow>
                            )}
                        </TableFooter>
                    </Table>
                </div>
            </div>
            <div className="bisheng-table-footer bg-background-login">
                <p className="desc">租户列表</p>
                <AutoPagination
                    className="float-right mr-6 w-full justify-end"
                    page={page}
                    pageSize={pageSize}
                    total={total}
                    onChange={(newPage) => setPage(newPage)}
                />
            </div>

            <Dialog open={openCreate} onOpenChange={(open) => setOpenCreate(open)}>
                <DialogContent className="sm:max-w-[520px]">
                    <DialogHeader>
                        <DialogTitle>创建租户</DialogTitle>
                    </DialogHeader>
                    <div className="flex flex-col gap-4">
                        <div>
                            <Label className="bisheng-label">租户编码</Label>
                            <Input
                                value={form.tenant_code}
                                placeholder="例如 tenant_demo"
                                maxLength={64}
                                onChange={(e) => setForm({ ...form, tenant_code: e.target.value })}
                            />
                        </div>
                        <div>
                            <Label className="bisheng-label">租户名称</Label>
                            <Input
                                value={form.tenant_name}
                                placeholder="请输入租户名称"
                                maxLength={128}
                                onChange={(e) => setForm({ ...form, tenant_name: e.target.value })}
                            />
                        </div>
                    </div>
                    <DialogFooter>
                        <Button variant="outline" className="h-10 w-[120px]" onClick={() => setOpenCreate(false)}>
                            取消
                        </Button>
                        <Button className="h-10 w-[120px]" onClick={handleCreate}>
                            确认
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>

            <Dialog open={!!editingTenant} onOpenChange={(open) => !open && setEditingTenant(null)}>
                <DialogContent className="sm:max-w-[520px]">
                    <DialogHeader>
                        <DialogTitle>编辑租户</DialogTitle>
                    </DialogHeader>
                    <div>
                        <Label className="bisheng-label">租户名称</Label>
                        <Input
                            value={editingTenant?.tenant_name || ""}
                            maxLength={128}
                            onChange={(e) =>
                                setEditingTenant((tenant) =>
                                    tenant ? { ...tenant, tenant_name: e.target.value } : tenant
                                )
                            }
                        />
                    </div>
                    <DialogFooter>
                        <Button variant="outline" className="h-10 w-[120px]" onClick={() => setEditingTenant(null)}>
                            取消
                        </Button>
                        <Button className="h-10 w-[120px]" onClick={handleUpdateName}>
                            确认
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </div>
    );
}
