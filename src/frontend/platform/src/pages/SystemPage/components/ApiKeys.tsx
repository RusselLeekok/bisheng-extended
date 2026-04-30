import { PlusIcon } from "@/components/bs-icons";
import { bsConfirm } from "@/components/bs-ui/alertDialog/useConfirm";
import { Button } from "@/components/bs-ui/button";
import { SearchInput } from "@/components/bs-ui/input";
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
  ApiKey,
  deleteApiKeyApi,
  disableApiKeyApi,
  enableApiKeyApi,
  getApiKeysApi,
  resetApiKeyApi,
} from "@/controllers/API/apiKey";
import { captureAndAlertRequestErrorHoc } from "@/controllers/request";
import { copyText } from "@/utils";
import { useTable } from "@/util/hook";
import { Check, Clipboard, Eye, EyeOff } from "lucide-react";
import { useMemo, useState } from "react";
import CreateApiKey from "./CreateApiKey";

function formatTime(value?: string) {
  if (!value) return "-";
  return value.replace("T", " ").slice(0, 19);
}

function maskApiKey(value: string) {
  if (!value) return "-";
  return "*".repeat(Math.min(Math.max(value.length, 24), 48));
}

function ApiKeyValue({ value }: { value: string }) {
  const { message } = useToast();
  const [visible, setVisible] = useState(false);
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    copyText(value).then(() => {
      setCopied(true);
      message({ variant: "success", description: "已复制" });
      setTimeout(() => setCopied(false), 1200);
    });
  };

  return (
    <div className="flex items-center gap-2 max-w-[420px]">
      <code className="truncate text-xs bg-muted px-2 py-1 rounded">
        {visible ? value : maskApiKey(value)}
      </code>
      <Button
        variant="ghost"
        size="icon"
        className="size-8"
        onClick={() => setVisible(!visible)}
        title={visible ? "隐藏" : "显示"}
      >
        {visible ? <EyeOff size={16} /> : <Eye size={16} />}
      </Button>
      <Button
        variant="ghost"
        size="icon"
        className="size-8"
        onClick={handleCopy}
        title="复制"
      >
        {copied ? <Check size={16} /> : <Clipboard size={16} />}
      </Button>
    </div>
  );
}

function ResourceSummary({ item }: { item: ApiKey }) {
  const resources = item.resources || [];

  if (!resources.length) {
    return <span className="text-gray-400">未授权功能</span>;
  }

  return (
    <div className="flex flex-wrap gap-1">
      {resources.map((resource) => (
        <span
          key={`${resource.resource_type}-${resource.resource_id}`}
          className="rounded bg-muted px-2 py-1 text-xs"
        >
          {resource.resource_type === "assistant" ? "助手" : "工作流"}：
          {resource.resource_name || resource.resource_id}
        </span>
      ))}
    </div>
  );
}

export default function ApiKeys() {
  const { page, pageSize, data, total, setPage, search, reload } = useTable(
    { pageSize: 20 },
    (param) =>
      getApiKeysApi({
        ...param,
        name: param.keyword,
      })
  );

  const [openCreate, setOpenCreate] = useState(false);
  const [current, setCurrent] = useState<ApiKey | null>(null);

  const tableData = useMemo(() => (data || []) as ApiKey[], [data]);
  const tableTotal = total || tableData.length;

  const openEdit = (item: ApiKey) => {
    setCurrent(item);
    setOpenCreate(true);
  };

  const closeModal = (open: boolean) => {
    setOpenCreate(open);
    if (!open) setCurrent(null);
  };

  const handleDelete = (item: ApiKey) => {
    bsConfirm({
      title: "提示",
      desc: `确认删除 API Key「${item.name}」吗？`,
      okTxt: "删除",
      onOk(next) {
        captureAndAlertRequestErrorHoc(deleteApiKeyApi(item.id).then(reload));
        next();
      },
    });
  };

  const handleToggleStatus = (item: ApiKey) => {
    const request =
      item.status === 1 ? disableApiKeyApi(item.id) : enableApiKeyApi(item.id);

    captureAndAlertRequestErrorHoc(request.then(reload));
  };

  const handleReset = (item: ApiKey) => {
    bsConfirm({
      title: "提示",
      desc: `确认重置 API Key「${item.name}」吗？旧 Key 将立即失效。`,
      okTxt: "重置",
      onOk(next) {
        captureAndAlertRequestErrorHoc(resetApiKeyApi(item.id).then(reload));
        next();
      },
    });
  };

  return (
    <div className="relative">
      <div className="h-[calc(100vh-128px)] overflow-y-auto pb-10">
        <div className="flex justify-end gap-6">
          <div className="w-[220px] relative">
            <SearchInput
              placeholder="搜索 API Key 名称"
              onChange={(e) => search(e.target.value)}
            />
          </div>
          <Button
            className="flex justify-around"
            onClick={() => {
              setCurrent(null);
              setOpenCreate(true);
            }}
          >
            <PlusIcon className="text-primary" />
            <span className="text-[#fff] mx-4">新增</span>
          </Button>
        </div>

        <Table className="mb-[50px]">
          <TableHeader>
            <TableRow>
              <TableHead className="w-[180px]">名称</TableHead>
              <TableHead>API Key</TableHead>
              <TableHead className="w-[240px]">可调用功能</TableHead>
              <TableHead className="w-[90px]">状态</TableHead>
              <TableHead className="w-[180px]">过期时间</TableHead>
              <TableHead className="w-[180px]">最后使用时间</TableHead>
              <TableHead className="w-[180px]">更新时间</TableHead>
              <TableHead className="text-right w-[220px]">操作</TableHead>
            </TableRow>
          </TableHeader>

          <TableBody>
            {tableData.map((item) => (
              <TableRow key={item.id}>
                <TableCell className="font-medium max-w-[180px] truncate">
                  {item.name}
                </TableCell>
                <TableCell>
                  <ApiKeyValue value={item.api_key} />
                </TableCell>
                <TableCell>
                  <ResourceSummary item={item} />
                </TableCell>
                <TableCell>
                  <span
                    className={
                      item.status === 1 ? "text-green-600" : "text-gray-400"
                    }
                  >
                    {item.status === 1 ? "启用" : "禁用"}
                  </span>
                </TableCell>
                <TableCell>{formatTime(item.expire_time)}</TableCell>
                <TableCell>{formatTime(item.last_used_time)}</TableCell>
                <TableCell>{formatTime(item.update_time)}</TableCell>
                <TableCell className="text-right whitespace-nowrap">
                  <Button
                    variant="link"
                    className="px-0"
                    onClick={() => openEdit(item)}
                  >
                    编辑
                  </Button>
                  <Button
                    variant="link"
                    className="px-0 pl-4"
                    onClick={() => handleReset(item)}
                  >
                    重置
                  </Button>
                  <Button
                    variant="link"
                    className={
                      item.status === 1
                        ? "text-red-500 px-0 pl-4"
                        : "text-green-500 px-0 pl-4"
                    }
                    onClick={() => handleToggleStatus(item)}
                  >
                    {item.status === 1 ? "禁用" : "启用"}
                  </Button>
                  <Button
                    variant="link"
                    className="text-red-500 px-0 pl-4"
                    onClick={() => handleDelete(item)}
                  >
                    删除
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>

          <TableFooter>
            {!tableData.length && (
              <TableRow>
                <TableCell colSpan={8} className="text-center text-gray-400">
                  暂无数据
                </TableCell>
              </TableRow>
            )}
          </TableFooter>
        </Table>
      </div>

      <div className="bisheng-table-footer bg-background-login">
        <p className="desc">API Key 列表</p>
        <AutoPagination
          className="float-right justify-end w-full mr-6"
          page={page}
          pageSize={pageSize}
          total={tableTotal}
          onChange={(newPage) => setPage(newPage)}
        />
      </div>

      <CreateApiKey
        open={openCreate}
        data={current}
        onClose={closeModal}
        onSave={reload}
      />
    </div>
  );
}
