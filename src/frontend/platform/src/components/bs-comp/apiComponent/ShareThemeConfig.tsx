import { Button } from "@/components/bs-ui/button";
import { defaultShareTheme, resolveShareAssetUrl, ShareTheme } from "@/components/bs-comp/chatComponent/shareTheme";
import { uploadFileWithProgress } from "@/modals/UploadModal/upload";
import { ImagePlus, Loader2, RotateCcw, X } from "lucide-react";
import type { ChangeEvent } from "react";
import { useRef, useState } from "react";

type ShareThemeConfigProps = {
  value: ShareTheme;
  onChange: (theme: ShareTheme) => void;
};

const colorFields: Array<{ key: keyof ShareTheme; label: string }> = [
  { key: "backgroundColor", label: "页面背景色" },
  { key: "fontColor", label: "字体颜色" },
  { key: "userBubbleColor", label: "用户气泡颜色" },
  { key: "botBubbleColor", label: "助手/工作流气泡颜色" },
];

export default function ShareThemeConfig({ value, onChange }: ShareThemeConfigProps) {
  const theme = { ...defaultShareTheme, ...value };

  const update = (key: keyof ShareTheme, nextValue: string) => {
    onChange({ ...theme, [key]: nextValue });
  };

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {colorFields.map((field) => (
          <ColorField
            key={field.key}
            label={field.label}
            value={String(theme[field.key] || "")}
            onChange={(nextValue) => update(field.key, nextValue)}
          />
        ))}
      </div>

      <div className="max-w-xs">
        <label className="mb-2 block text-sm font-medium text-foreground">字体大小</label>
        <div className="flex items-center gap-2">
          <input
            className="h-9 w-24 rounded-md border border-input bg-background px-3 text-sm outline-none focus:border-primary"
            min={12}
            max={24}
            type="number"
            value={theme.fontSize || defaultShareTheme.fontSize}
            onChange={(event) => update("fontSize", event.target.value)}
          />
          <span className="text-sm text-muted-foreground">px</span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <IconField
          label="用户图标"
          value={theme.userIcon}
          onChange={(nextValue) => update("userIcon", nextValue)}
        />
        <IconField
          label="助手/工作流图标"
          value={theme.botIcon}
          onChange={(nextValue) => update("botIcon", nextValue)}
        />
      </div>

      <Button variant="outline" size="sm" onClick={() => onChange({ ...defaultShareTheme })}>
        <RotateCcw className="mr-1 size-4" />
        恢复默认
      </Button>
    </div>
  );
}

function ColorField({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return (
    <label className="block">
      <span className="mb-2 block text-sm font-medium text-foreground">{label}</span>
      <div className="flex items-center gap-2">
        <input
          className="h-9 w-12 cursor-pointer rounded-md border border-input bg-background p-1"
          type="color"
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
        <input
          className="h-9 flex-1 rounded-md border border-input bg-background px-3 text-sm outline-none focus:border-primary"
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
      </div>
    </label>
  );
}

function IconField({ label, value, onChange }: { label: string; value?: string; onChange: (value: string) => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);

  const handleSelect = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!file.type.startsWith("image/")) return;

    setUploading(true);
    try {
      const res = await uploadFileWithProgress(file, () => { }, "icon");
      const path = res?.relative_path || res?.file_path || res?.url || res?.path || "";
      path && onChange(path);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div>
      <span className="mb-2 block text-sm font-medium text-foreground">{label}</span>
      <div className="flex items-center gap-3">
        <button
          className="flex h-12 w-12 items-center justify-center overflow-hidden rounded-full border border-dashed border-border bg-background hover:border-primary"
          type="button"
          onClick={() => inputRef.current?.click()}
        >
          {uploading ? (
            <Loader2 className="size-5 animate-spin text-muted-foreground" />
          ) : value ? (
            <img className="h-full w-full object-cover" src={resolveShareAssetUrl(value)} alt="" />
          ) : (
            <ImagePlus className="size-5 text-muted-foreground" />
          )}
        </button>
        <input ref={inputRef} accept="image/png,image/jpeg,image/webp" className="hidden" type="file" onChange={handleSelect} />
        <div className="min-w-0 flex-1 text-sm text-muted-foreground">
          {value ? <span className="block truncate">{value}</span> : <span>可选，点击上传图标</span>}
        </div>
        {value && (
          <Button variant="ghost" size="icon" onClick={() => onChange("")}>
            <X className="size-4" />
          </Button>
        )}
      </div>
    </div>
  );
}
