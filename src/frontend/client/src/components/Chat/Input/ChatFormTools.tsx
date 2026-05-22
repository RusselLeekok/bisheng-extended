import {
  FileText,
  GlobeIcon,
  KeyRound,
  Pencil,
  Settings2Icon,
  Hammer,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRecoilValue } from "recoil";
import { Switch } from "~/components/ui";
import { Select, SelectContent, SelectTrigger } from "~/components/ui/Select";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "~/components/ui/Tooltip2";
import { useGetBsConfig, useModelBuilding } from "~/data-provider";
import { useLocalize } from "~/hooks";
import store from "~/store";

import { BsConfig } from "~/data-provider/data-provider/src";
import { cn } from "~/utils";

// 工具
export const ChatToolDown = ({
  linsi,
  tools,
  setTools,
  config,
  searchType,
  setSearchType,
  disabled,
}: {
  linsi: boolean;
  config?: BsConfig;
  searchType: string;
  setSearchType: (type: string) => void;
  disabled: boolean;
}) => {
  const [building] = useModelBuilding();
  const localize = useLocalize();

  // 每次重置工具
  useEffect(() => {
    setSearchType("");
  }, []);

  if (!linsi && !config?.webSearch.enabled) return null;
  if (linsi) return <LinsiTools tools={tools} setTools={setTools} />;

  return (
    <Select disabled={disabled}>
      <SelectTrigger
        className={cn(
          "h-7 rounded-full px-2 data-[state=open]:border-blue-500",
          searchType === "netSearch" && "bg-blue-100"
        )}
      >
        <div
          className={cn(
            "flex gap-2",
            searchType === "netSearch" && "text-blue-600"
          )}
        >
          <Settings2Icon size="16" />
          <span className="text-xs font-normal">
            {localize("com_tools_title")}
          </span>
        </div>
      </SelectTrigger>
      <SelectContent className="bg-white rounded-xl p-2 w-52">
        {config?.webSearch.enabled && (
          <div className="flex justify-between">
            <div className="flex gap-2 items-center">
              <GlobeIcon className="" size="16" />
              <span className="text-xs font-normal">
                {localize("com_tools_web_search")}
              </span>
            </div>
            <Switch
              className="data-[state=checked]:bg-blue-600"
              disabled={disabled}
              checked={searchType === "netSearch"}
              onCheckedChange={(val) => {
                if (searchType === "netSearch") {
                  setSearchType("");
                } else {
                  setSearchType("netSearch");
                }
              }}
            ></Switch>
          </div>
        )}
      </SelectContent>
    </Select>
  );
};

const LinsiTools = ({ tools, setTools }) => {
  const { data: bsConfig } = useGetBsConfig();
  const localize = useLocalize();
  const lang = useRecoilValue(store.lang);
  const [open, setOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const defaultTools = [
      {
        id: "pro_knowledge",
        name: localize("com_tools_org_knowledge"),
        icon: <KeyRound size="16" />,
        checked: true,
      },
      {
        id: "knowledge",
        name: localize("com_tools_personal_knowledge"),
        icon: <Pencil size="16" />,
        checked: true,
      },
    ];
    if (bsConfig) {
      const configTools = bsConfig.linsightConfig?.tools || [];
      const newTools = configTools.map((tool) => ({
        id: tool.id,
        name: tool.name,
        icon: <Hammer size="16" />,
        checked: true,
        data: tool,
      }));
      setTools((prevTools) => {
        const nextTools = [...defaultTools, ...newTools];
        const isSame =
          prevTools.length === nextTools.length &&
          prevTools.every((tool, index) => {
            const nextTool = nextTools[index];
            return tool.id === nextTool.id && tool.name === nextTool.name && tool.checked === nextTool.checked;
          });

        return isSame ? prevTools : nextTools;
      });
    }
  }, [bsConfig, lang, localize, setTools]);

  useEffect(() => {
    if (!open) return;

    const handlePointerDown = (event: MouseEvent) => {
      if (!dropdownRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    return () => document.removeEventListener("mousedown", handlePointerDown);
  }, [open]);

  const active = useMemo(() => tools.some((tool) => tool.checked), [tools]);

  return (
    <div ref={dropdownRef} className="relative">
      <button
        type="button"
        className={cn(
          "h-7 rounded-full border border-input bg-white px-2 text-sm shadow-sm dark:bg-transparent",
          "flex items-center justify-between gap-2 whitespace-nowrap",
          open && "border-blue-500"
        )}
        onClick={() => setOpen((value) => !value)}
      >
        <div className={cn("flex gap-2", active && "text-blue-600")}>
          <Settings2Icon size="16" />
          <span className="text-xs font-normal">
            {localize("com_tools_title")}
          </span>
        </div>
      </button>
      {open && (
        <div className="absolute bottom-full left-0 z-50 mb-2 w-64 rounded-xl border border-[#DEE3EF] bg-white p-2 shadow-md dark:border-[#484B57] dark:bg-gray-850">
        {tools.map((tool) => {
          return (
            <label key={tool.id} className="mb-3.5 flex cursor-pointer justify-between last:mb-0">
              <div className="flex gap-2 items-center">
                {tool.icon}
                <span className="max-w-36 text-xs font-normal line-clamp-1 flex-1 grow overflow-hidden">
                  {tool.name}
                </span>
              </div>
              <input
                type="checkbox"
                className="h-4 w-4 accent-blue-600"
                checked={tool.checked}
                onChange={(event) =>
                  setTools(
                    tools.map((t) =>
                      t.id === tool.id ? { ...t, checked: event.target.checked } : t
                    )
                  )
                }
              />
            </label>
          );
        })}
        </div>
      )}
    </div>
  );
};
