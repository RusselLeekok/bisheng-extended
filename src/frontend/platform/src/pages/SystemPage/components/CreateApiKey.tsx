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
import { useToast } from "@/components/bs-ui/toast/use-toast";
import {
  ApiKey,
  createApiKeyApi,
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

const initForm = {
  name: "",
  description: "",
  expire_time: "",
};

function toDatetimeLocal(value?: string) {
  if (!value) return "";
  return value.replace(" ", "T").slice(0, 16);
}

export default function CreateApiKey({ open, data, onClose, onSave }: Props) {
  const { message } = useToast();
  const [form, setForm] = useState(initForm);

  useEffect(() => {
    if (!open) return;

    if (data) {
      setForm({
        name: data.name || "",
        description: data.description || "",
        expire_time: toDatetimeLocal(data.expire_time),
      });
    } else {
      setForm(initForm);
    }
  }, [open, data]);

  const handleCancel = () => {
    setForm(initForm);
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
    };

    const request = data
      ? updateApiKeyApi(data.id, payload)
      : createApiKeyApi(payload);

    captureAndAlertRequestErrorHoc(
      request.then(() => {
        message({
          title: "提示",
          description: data ? "API Key 已更新" : "API Key 已创建",
          variant: "success",
        });
        setForm(initForm);
        onClose(false);
        onSave();
      })
    );
  };

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-[560px]">
        <DialogHeader>
          <DialogTitle>{data ? "编辑 API Key" : "创建 API Key"}</DialogTitle>
        </DialogHeader>

        <div className="flex flex-col gap-4 mb-4">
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
              placeholder="可选"
              className="min-h-[96px]"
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
