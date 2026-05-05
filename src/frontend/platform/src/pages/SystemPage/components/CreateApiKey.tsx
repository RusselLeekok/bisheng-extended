import { Button } from "@/components/bs-ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/bs-ui/dialog";
import { Input, Textarea } from "@/components/bs-ui/input";
import { Label } from "@/components/bs-ui/label";
import { Switch } from "@/components/bs-ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/bs-ui/table";
import {
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/bs-ui/tabs";
import { useToast } from "@/components/bs-ui/toast/use-toast";
import {
  ApiKey,
  ApiKeyResource,
  createApiKeyApi,
  getApiKeyResourcesApi,
  updateApiKeyApi,
} from "@/controllers/API/apiKey";
import { captureAndAlertRequestErrorHoc } from "@/controllers/request";
import { useEffect, useState } from "react";

type Props = {
  open: boolean;
  data?: ApiKey | null;
  onClose: (open: boolean) => void;
  onSave: () => void;
};

type ResourceType = "assistant" | "workflow";

type ResourceItem = {
  id: string;
  name: string;
  user_name?: string;
  resource_type: ResourceType;
};

const getInitForm = () => ({
  name: "",
  description: "",
  expire_time: "",
  resources: [] as ApiKeyResource[],
});

function toDatetimeLocal(value?: string) {
  if (!value) return "";
  return value.replace(" ", "T").slice(0, 16);
}

export default function CreateApiKey({ open, data, onClose, onSave }: Props) {
  const { message } = useToast();

  const [form, setForm] = useState(getInitForm());
  const [assistants, setAssistants] = useState<ResourceItem[]>([]);
  const [workflows, setWorkflows] = useState<ResourceItem[]>([]);
  const [activeTab, setActiveTab] = useState<ResourceType>("assistant");
  const [loadingResources, setLoadingResources] = useState(false);

  useEffect(() => {
    if (!open) return;

    if (data) {
      setForm({
        name: data.name || "",
        description: data.description || "",
        expire_time: toDatetimeLocal(data.expire_time),
        resources: data.resources || [],
      });
    } else {
      setForm(getInitForm());
    }

    setActiveTab("assistant");
  }, [open, data]);

  useEffect(() => {
    if (!open) return;

    setLoadingResources(true);
    getApiKeyResourcesApi()
      .then((res) => {
        const resources = res.data || [];
        setAssistants(
          resources
            .filter((item) => item.resource_type === "assistant")
            .map((item) => ({
              id: item.id,
              name: item.name,
              user_name: item.user_name,
              resource_type: "assistant" as const,
            }))
        );

        setWorkflows(
          resources
            .filter((item) => item.resource_type === "workflow")
            .map((item) => ({
              id: item.id,
              name: item.name,
              user_name: item.user_name,
              resource_type: "workflow" as const,
            }))
        );
      })
      .finally(() => setLoadingResources(false));
  }, [open]);

  const isChecked = (resourceType: ResourceType, resourceId: string) => {
    return form.resources.some(
      (item) =>
        item.resource_type === resourceType &&
        item.resource_id === resourceId
    );
  };

  const toggleResource = (resource: ResourceItem, checked: boolean) => {
    setForm((prev) => {
      const resources = prev.resources.filter(
        (item) =>
          !(
            item.resource_type === resource.resource_type &&
            item.resource_id === resource.id
          )
      );

      if (checked) {
        resources.push({
          resource_type: resource.resource_type,
          resource_id: resource.id,
          resource_name: resource.name,
        });
      }

      return {
        ...prev,
        resources,
      };
    });
  };

  const handleCancel = () => {
    setForm(getInitForm());
    onClose(false);
  };

  const handleConfirm = () => {
    if (!form.name.trim()) {
      return message({
        title: "提示",
        description: "请输入 API Key 名称",
        variant: "warning",
      });
    }

    const payload = {
      name: form.name.trim(),
      description: form.description || undefined,
      expire_time: form.expire_time || undefined,
      resources: form.resources,
    };

    const request = data
      ? updateApiKeyApi(data.id, payload)
      : createApiKeyApi(payload);

    captureAndAlertRequestErrorHoc(
      request.then(() => {
        message({
          title: "提示",
          description: data ? "API Key 更新成功" : "API Key 创建成功",
          variant: "success",
        });
        setForm(getInitForm());
        onClose(false);
        onSave();
      })
    );
  };

  const renderResourceTable = (list: ResourceItem[]) => {
    return (
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>名称</TableHead>
            <TableHead>创建人</TableHead>
            <TableHead className="text-center w-[120px]">使用权限</TableHead>
          </TableRow>
        </TableHeader>

        <TableBody>
          {loadingResources ? (
            <TableRow>
              <TableCell colSpan={3} className="text-center text-muted-foreground">
                加载中...
              </TableCell>
            </TableRow>
          ) : list.length ? (
            list.map((item) => (
              <TableRow key={item.id}>
                <TableCell className="font-medium">{item.name}</TableCell>
                <TableCell>{item.user_name || "-"}</TableCell>
                <TableCell className="text-center">
                  <Switch
                    checked={isChecked(item.resource_type, item.id)}
                    onCheckedChange={(checked) => toggleResource(item, checked)}
                  />
                </TableCell>
              </TableRow>
            ))
          ) : (
            <TableRow>
              <TableCell colSpan={3} className="text-center text-muted-foreground">
                暂无已上线功能
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>
    );
  };

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-[720px]">
        <DialogHeader>
          <DialogTitle>{data ? "编辑 API Key" : "新增 API Key"}</DialogTitle>
        </DialogHeader>

        <div className="flex flex-col gap-4 mb-4 max-h-[72vh] overflow-y-auto pr-1">
          <div>
            <Label className="bisheng-label">名称</Label>
            <Input
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              placeholder="请输入 API Key 名称"
              className="h-[48px]"
            />
          </div>

          <div>
            <Label className="bisheng-label">描述</Label>
            <Textarea
              value={form.description}
              onChange={(e) =>
                setForm({ ...form, description: e.target.value })
              }
              placeholder="请输入描述"
              className="min-h-[80px]"
            />
          </div>

          <div>
            <Label className="bisheng-label">过期时间</Label>
            <Input
              type="datetime-local"
              value={form.expire_time}
              onChange={(e) =>
                setForm({ ...form, expire_time: e.target.value })
              }
              className="h-[48px]"
            />
          </div>

          <div className="pt-2">
            <Label className="bisheng-label">可调用功能</Label>

            <Tabs
              value={activeTab}
              onValueChange={(value) => setActiveTab(value as ResourceType)}
              className="mt-2"
            >
              <TabsList className="border-b rounded-none bg-transparent p-0 h-auto w-full justify-start">
                <TabsTrigger
                  value="assistant"
                  className="rounded-none border-b-2 border-transparent bg-transparent text-gray-600 shadow-none data-[state=active]:bg-transparent data-[state=active]:border-primary data-[state=active]:text-primary data-[state=active]:shadow-none"
                >
                  助手权限
                </TabsTrigger>
                <TabsTrigger
                  value="workflow"
                  className="rounded-none border-b-2 border-transparent bg-transparent text-gray-600 shadow-none data-[state=active]:bg-transparent data-[state=active]:border-primary data-[state=active]:text-primary data-[state=active]:shadow-none"
                >
                  工作流权限
                </TabsTrigger>
              </TabsList>

              <TabsContent value="assistant" className="mt-4">
                {renderResourceTable(assistants)}
              </TabsContent>

              <TabsContent value="workflow" className="mt-4">
                {renderResourceTable(workflows)}
              </TabsContent>
            </Tabs>
          </div>
        </div>

        <DialogFooter>
          <Button
            variant="outline"
            className="h-10 w-[120px] px-16"
            onClick={handleCancel}
          >
            取消
          </Button>
          <Button className="px-16 h-10 w-[120px]" onClick={handleConfirm}>
            确认
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
