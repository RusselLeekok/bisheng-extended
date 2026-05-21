import { useEffect, useState, useMemo } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  Check,
  BookOpen,
  BookOpenText,
  Loader2,
  SearchIcon,
} from "lucide-react";
import { Switch, Input } from "~/components/ui";
import { Select, SelectContent, SelectTrigger } from "~/components/ui/Select";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "~/components/ui/Tooltip2";
import { useLocalize } from "~/hooks";
import { useGetOrgToolList, useGetPersonalKnowledgeList, useModelBuilding } from "~/data-provider";
import { BsConfig } from "~/data-provider/data-provider/src";
import { cn } from "~/utils";
import { useToastContext } from "~/Providers";

// Custom Hook: Debounce value
function useDebounce<T>(value: T, delay: number): T {
  const [debouncedValue, setDebouncedValue] = useState<T>(value);
  useEffect(() => {
    const handler = setTimeout(() => setDebouncedValue(value), delay);
    return () => clearTimeout(handler);
  }, [value, delay]);
  return debouncedValue;
}
const PERSONAL_KB_PREFIX = "personal_knowledge_";
const isPersonalKnowledgeItem = (id: string | number) => String(id).startsWith(PERSONAL_KB_PREFIX);
const toPersonalKnowledgeId = (id: string | number) => `${PERSONAL_KB_PREFIX}${id}`;

export const ChatKnowledge = ({
  config,
  disabled,
  searchType,
  setSearchType,
  enableOrgKb,
  setEnableOrgKb,
  selectedOrgKbs,
  setSelectedOrgKbs,
}: {
  config?: BsConfig;
  disabled: boolean;
  searchType: string;
  setSearchType: React.Dispatch<React.SetStateAction<string>>;
  enableOrgKb: boolean;
  setEnableOrgKb: (v: boolean) => void;
  selectedOrgKbs: { id: string | number; name: string }[];
  setSelectedOrgKbs: React.Dispatch<
    React.SetStateAction<{ id: string | number; name: string }[]>
  >;
}) => {
  const [building] = useModelBuilding();
  const localize = useLocalize();
  const PAGE_SIZE = 20;
  const MAX_ORG_KB = 50;

  // Search and Pagination State
  const [keyword, setKeyword] = useState("");
  const debouncedKeyword = useDebounce(keyword, 500);
  const [page, setPage] = useState(1);
  const [allOrgKbs, setAllOrgKbs] = useState<any[]>([]);
  const [hasMore, setHasMore] = useState(true);
  const [personalKeyword, setPersonalKeyword] = useState("");
  const debouncedPersonalKeyword = useDebounce(personalKeyword, 500);
  const [personalPage, setPersonalPage] = useState(1);
  const [allPersonalKbs, setAllPersonalKbs] = useState<any[]>([]);
  const [personalHasMore, setPersonalHasMore] = useState(true);
  const { showToast } = useToastContext();
  const queryClient = useQueryClient();

  // Fetch Data
  const { data: currentPageData, isFetching, refetch: refetchOrgKnowledgeList } = useGetOrgToolList({
    page,
    page_size: PAGE_SIZE,
    name: debouncedKeyword,
  });
  const {
    data: currentPersonalPageData,
    isFetching: isFetchingPersonal,
    refetch: refetchPersonalKnowledgeList,
  } = useGetPersonalKnowledgeList({
    page: personalPage,
    page_size: PAGE_SIZE,
    name: debouncedPersonalKeyword,
  });

  // Reset list when search keyword changes
  useEffect(() => {
    setPage(1);
    setAllOrgKbs([]);
    setHasMore(true);
  }, [debouncedKeyword]);

  useEffect(() => {
    setPersonalPage(1);
    setAllPersonalKbs([]);
    setPersonalHasMore(true);
  }, [debouncedPersonalKeyword]);

  useEffect(() => {
    const refreshOrgKnowledgeList = () => {
      setPage(1);
      setAllOrgKbs([]);
      setHasMore(true);
      queryClient.invalidateQueries(["OrgTools"]);
      refetchOrgKnowledgeList();
    };

    const refreshPersonalKnowledgeList = () => {
      setPersonalPage(1);
      setAllPersonalKbs([]);
      setPersonalHasMore(true);
      queryClient.invalidateQueries(["PersonalKnowledgeList"]);
      refetchPersonalKnowledgeList();
    };

    const handlePayload = (payload: any) => {
      if (payload?.type !== "knowledge-list:changed") return;
      if (payload.scope === "organization") refreshOrgKnowledgeList();
      if (payload.scope === "personal") refreshPersonalKnowledgeList();
    };

    const handleMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) return;
      handlePayload(event.data);
    };

    const handleStorage = (event: StorageEvent) => {
      if (event.key !== "knowledge-list:changed" || !event.newValue) return;
      try {
        handlePayload(JSON.parse(event.newValue));
      } catch (error) {
        console.error("Failed to parse knowledge list change event:", error);
      }
    };

    const handleCustomEvent = (event: Event) => {
      handlePayload((event as CustomEvent).detail);
    };

    window.addEventListener("message", handleMessage);
    window.addEventListener("storage", handleStorage);
    window.addEventListener("knowledge-list:changed", handleCustomEvent);

    return () => {
      window.removeEventListener("message", handleMessage);
      window.removeEventListener("storage", handleStorage);
      window.removeEventListener("knowledge-list:changed", handleCustomEvent);
    };
  }, [queryClient, refetchOrgKnowledgeList, refetchPersonalKnowledgeList]);

  // Accumulate data when page or response changes
  useEffect(() => {
    if (currentPageData) {
      setAllOrgKbs((prev) => {
        if (page === 1) return [...currentPageData];
        const newItems = currentPageData.filter(
          (item: any) => !prev.some((p) => p.id === item.id)
        );
        return [...prev, ...newItems];
      });
      setHasMore(currentPageData.length === PAGE_SIZE);
    }
  }, [currentPageData, page, debouncedKeyword]);

  useEffect(() => {
    if (currentPersonalPageData) {
      setAllPersonalKbs((prev) => {
        if (personalPage === 1) return [...currentPersonalPageData];
        const newItems = currentPersonalPageData.filter(
          (item: any) => !prev.some((p) => p.id === item.id)
        );
        return [...prev, ...newItems];
      });
      setPersonalHasMore(currentPersonalPageData.length === PAGE_SIZE);
    }
  }, [currentPersonalPageData, personalPage, debouncedPersonalKeyword]);

  // Infinite Scroll Handler
  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const { scrollTop, scrollHeight, clientHeight } = e.currentTarget;
    if (
      scrollHeight - scrollTop <= clientHeight + 10 &&
      !isFetching &&
      hasMore
    ) {
      setPage((prev) => prev + 1);
    }
  };

  const handlePersonalScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const { scrollTop, scrollHeight, clientHeight } = e.currentTarget;
    if (
      scrollHeight - scrollTop <= clientHeight + 10 &&
      !isFetchingPersonal &&
      personalHasMore
    ) {
      setPersonalPage((prev) => prev + 1);
    }
  };

  const toggleOrgKb = (kb: { id: string | number; name: string }) => {
    setSelectedOrgKbs((prev) => {
      const exists = prev.some((i) => i.id === kb.id);
      if (exists) return prev.filter((i) => i.id !== kb.id);
      const orgKbCount = prev.filter((item) => !isPersonalKnowledgeItem(item.id)).length;
      if (orgKbCount >= MAX_ORG_KB) {
        showToast({
          message: localize("kbLimitReached"),
          status: "error",
        });
        return prev;
      }
      return [{ id: kb.id, name: kb.name }, ...prev];
    });
  };
  const togglePersonalKb = (kb: { id: string | number; name: string }) => {
    const personalId = toPersonalKnowledgeId(kb.id);
    setSelectedOrgKbs((prev) => {
      const exists = prev.some((i) => i.id === personalId);
      if (exists) return prev.filter((i) => i.id !== personalId);
      return [{ id: personalId, name: kb.name }, ...prev];
    });
  };
  useEffect(() => {
    if (searchType !== "knowledgeSearch") {
      setSelectedOrgKbs((prev) => prev.filter((kb) => !isPersonalKnowledgeItem(kb.id)));
    }
  }, [searchType]);

  useEffect(() => {
    if (!enableOrgKb) {
      // 仅删除组织 KB
      setSelectedOrgKbs((prev) =>
        prev.filter((kb) => isPersonalKnowledgeItem(kb.id))
      );
    }
  }, [enableOrgKb, setSelectedOrgKbs]);

  useEffect(() => {
    if (!selectedOrgKbs.length && !enableOrgKb) {
      setSelectedOrgKbs([]);
      setEnableOrgKb(false);
    }
  }, []);

  return (
    <Select disabled={disabled}>
      <SelectTrigger
        className={cn(
          "h-7 rounded-full px-2 data-[state=open]:border-blue-500",
          (searchType === "knowledgeSearch" || enableOrgKb) && "bg-blue-100"
        )}
      >
        <div
          className={cn(
            "flex gap-2 items-center ",
            (searchType === "knowledgeSearch" || enableOrgKb) && "text-blue-600"
          )}
        >
          <BookOpenText size={16} />
          <span className="text-xs">
            {localize("com_tools_knowledge_base")}
          </span>
        </div>
      </SelectTrigger>

      <SelectContent className="bg-white rounded-xl p-3 w-64 max-h-[72vh] overflow-y-auto shadow-lg border">
        {/* Section 1: Personal Knowledge Base */}

        <div className="flex justify-between items-center">
          <div className="flex gap-2 items-center">
            <BookOpen
              size={16}
              color="#595959"
              strokeWidth={2.75}
              className="text-slate-500"
            />
            <span className="text-xs font-medium">
              {localize("com_tools_personal_knowledge")}
            </span>
          </div>
          <Tooltip delayDuration={200}>
            <TooltipTrigger asChild>
              <div>
                <Switch
                  className="data-[state=checked]:bg-blue-600"
                  disabled={building || disabled}
                  checked={searchType === "knowledgeSearch"}
                  onCheckedChange={(val) =>
                    setSearchType(val ? "knowledgeSearch" : "")
                  }
                />
              </div>
            </TooltipTrigger>
            {building && (
              <TooltipContent>
                {localize("com_tools_knowledge_rebuilding")}
              </TooltipContent>
            )}
          </Tooltip>
        </div>

        {searchType === "knowledgeSearch" && (
          <div className="mt-3">
            <div className="relative">
              <Input
                className="h-8 text-xs mb-2 bg-slate-50 border-none focus-visible:ring-1 focus-visible:ring-blue-500 pr-8"
                placeholder={localize("com_tools_knowledge_base_search")}
                value={personalKeyword}
                onChange={(e) => setPersonalKeyword(e.target.value)}
              />
              <SearchIcon
                className="absolute right-2 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400"
                aria-hidden="true"
              />
            </div>

            <div
              className="max-h-40 overflow-y-auto custom-scrollbar"
              onScroll={handlePersonalScroll}
            >
              {allPersonalKbs.map((item) => {
                const checked = selectedOrgKbs.some((kb) => kb.id === toPersonalKnowledgeId(item.id));
                return (
                  <div
                    key={item.id}
                    onClick={() => togglePersonalKb(item)}
                    className="flex justify-between items-center px-2 py-2 rounded-md cursor-pointer text-xs hover:bg-slate-50 group"
                  >
                    <span className="truncate flex-1 pr-2 text-slate-700">
                      {item.name}
                    </span>
                    {checked && (
                      <Check size={14} className="text-blue-600 shrink-0" />
                    )}
                  </div>
                );
              })}

              {isFetchingPersonal && (
                <div className="flex justify-center py-2">
                  <Loader2 size={14} className="animate-spin text-slate-400" />
                </div>
              )}

              {!isFetchingPersonal && allPersonalKbs.length === 0 && (
                <div className="text-center text-xs text-slate-400 py-6">
                  {localize("com_tools_no_results")}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Section 2: Organization Knowledge Base */}
        <div className="flex justify-between items-center mt-3  -ml-0.5">
          <div className="flex gap-2 items-center">
            <img
              className="size-5 text-slate-500"
              src={__APP_ENV__.BASE_URL + "/assets/books.svg"}
              alt=""
            />
            <span className="text-xs font-medium">
              {localize("com_tools_org_knowledge")}
            </span>
          </div>
          <Switch
            checked={enableOrgKb}
            onCheckedChange={setEnableOrgKb}
            disabled={disabled}
            className="data-[state=checked]:bg-blue-600"
          />
        </div>

        {/* Org KB Search and List */}
        {enableOrgKb && (
          <div className="mt-3">
            <div className="relative">
              <Input
                className="h-8 text-xs mb-2 bg-slate-50 border-none focus-visible:ring-1 focus-visible:ring-blue-500 pr-8" // 新增 pr-8 给图标留空间
                placeholder={localize("com_tools_knowledge_base_search")}
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
              />
              {/* 搜索图标 - 固定在输入框右侧 */}
              <SearchIcon
                className="absolute right-2 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400"
                aria-hidden="true"
              />
            </div>

            <div
              className="max-h-52 overflow-y-auto custom-scrollbar"
              onScroll={handleScroll}
            >
              {allOrgKbs.map((item) => {
                const checked = selectedOrgKbs.some((kb) => kb.id === item.id);
                return (
                  <div
                    key={item.id}
                    onClick={() => toggleOrgKb(item)}
                    className="flex justify-between items-center px-2 py-2 rounded-md cursor-pointer text-xs hover:bg-slate-50 group"
                  >
                    <span className="truncate flex-1 pr-2 text-slate-700">
                      {item.name}
                    </span>
                    {checked && (
                      <Check size={14} className="text-blue-600 shrink-0" />
                    )}
                  </div>
                );
              })}

              {/* Loading & Empty State Feedback */}
              {isFetching && (
                <div className="flex justify-center py-2">
                  <Loader2 size={14} className="animate-spin text-slate-400" />
                </div>
              )}

              {/* {allOrgKbs.length === 0 && (
                <div className="text-center text-[10px] text-slate-400 py-2 border-t mt-1">
                  {localize("com_tools_no_more")}
                </div>
              )} */}

              {!isFetching && allOrgKbs.length === 0 && (
                <div className="text-center text-xs text-slate-400 py-6">
                  {localize("com_tools_no_results")}
                </div>
              )}
            </div>
          </div>
        )}
      </SelectContent>
    </Select>
  );
};
