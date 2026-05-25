import { Button } from "@/components/bs-ui/button";
import { DatePicker } from "@/components/bs-ui/calendar/datePicker";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/bs-ui/dialog";
import { Input } from "@/components/bs-ui/input";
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
import {
  ApiInvokeRecord,
  getApiInvokeHistoryApi,
  getApiInvokeRecordsApi,
} from "@/controllers/API/apiKey";
import { useTable } from "@/util/hook";
import { formatDate } from "@/util/utils";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

function formatTime(value?: string) {
  if (!value) return "-";
  return value.replace("T", " ").slice(0, 19);
}

function parseMessage(message: any) {
  if (message == null) return "";
  if (typeof message !== "string") return message;

  try {
    return JSON.parse(message);
  } catch {
    return message;
  }
}

function stringifyMessage(message: any) {
  const parsed = parseMessage(message);
  if (typeof parsed === "string") return parsed;
  if (parsed?.msg) return parsed.msg;
  if (parsed?.guide_word) return parsed.guide_word;
  if (parsed?.guide_question) return parsed.guide_question;
  if (parsed?.input_msg) return parsed.input_msg;
  if (parsed?.input_schema?.value) return JSON.stringify(parsed.input_schema.value, null, 2);
  if (parsed?.status_code && parsed?.message) return parsed.message;

  return JSON.stringify(parsed, null, 2);
}

function getRecordSummary(record: ApiInvokeRecord) {
  return stringifyMessage(record.latest_message?.message).slice(0, 80) || "-";
}

type FilterState = {
  flow_name: string;
  api_key_name: string;
  start_time?: Date;
  end_time?: Date;
};

function createTodayFilters(): FilterState {
  const startTime = new Date();
  startTime.setHours(0, 0, 0, 0);

  const endTime = new Date();
  endTime.setHours(23, 59, 59, 999);

  return {
    flow_name: "",
    api_key_name: "",
    start_time: startTime,
    end_time: endTime,
  };
}

function formatFilterTime(value?: Date) {
  if (!value) return undefined;
  return formatDate(value, "yyyy-MM-dd HH:mm:ss");
}

function formatFiltersForRequest(filters: FilterState) {
  return {
    flow_name: filters.flow_name.trim(),
    api_key_name: filters.api_key_name.trim(),
    start_time: formatFilterTime(filters.start_time),
    end_time: formatFilterTime(filters.end_time),
  };
}

function MessageItem({ message }: { message: any }) {
  const { t } = useTranslation();
  const isUser = message.category === "question" || message.is_bot === false;
  const content = stringifyMessage(message.message || message.intermediate_steps);
  const categoryLabel = message.category
    ? t(`system.apiInvokeCategory.${message.category}`, { defaultValue: message.category })
    : "-";

  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[78%] rounded-md border px-4 py-3 text-sm ${
          isUser ? "bg-primary text-primary-foreground" : "bg-muted/40"
        }`}
      >
        <div className={`mb-2 text-xs ${isUser ? "text-primary-foreground/80" : "text-muted-foreground"}`}>
          {categoryLabel} | {formatTime(message.create_time)}
        </div>
        <pre className="whitespace-pre-wrap break-words font-sans leading-6">{content || "-"}</pre>
      </div>
    </div>
  );
}

function ApiInvokeDetail({ record }: { record: ApiInvokeRecord }) {
  const { t } = useTranslation();
  const [messages, setMessages] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!record?.chat_id) return;

    setLoading(true);
    getApiInvokeHistoryApi({
      chat_id: record.chat_id,
      flow_id: record.flow_id,
    })
      .then((res) => setMessages(res || []))
      .finally(() => setLoading(false));
  }, [record]);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-3 rounded-md border bg-muted/20 p-4 md:grid-cols-2">
        <div>
          <div className="text-xs text-muted-foreground">{t("system.apiInvokeApplication")}</div>
          <div className="mt-1 truncate text-sm font-medium">{record.flow_name || "-"}</div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">{t("system.apiInvokeApiName")}</div>
          <div className="mt-1 truncate text-sm font-medium">{record.api_key_name || "-"}</div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">{t("system.apiInvokeChatId")}</div>
          <div className="mt-1 truncate text-sm font-medium">{record.chat_id}</div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">{t("system.apiInvokeTime")}</div>
          <div className="mt-1 text-sm font-medium">{formatTime(record.create_time)}</div>
        </div>
      </div>

      <div className="max-h-[58vh] space-y-4 overflow-y-auto rounded-md border bg-background p-4">
        {loading ? (
          <div className="py-16 text-center text-sm text-muted-foreground">{t("system.apiKeyLoading")}</div>
        ) : messages.length ? (
          messages.map((message) => <MessageItem key={message.id} message={message} />)
        ) : (
          <div className="py-16 text-center text-sm text-muted-foreground">{t("system.apiInvokeNoMessages")}</div>
        )}
      </div>
    </div>
  );
}

export default function ApiInvokeRecords() {
  const { t } = useTranslation();
  const defaultFilters = useMemo(() => createTodayFilters(), []);
  const { page, pageSize, data, total, setPage, filterData } = useTable(
    { pageSize: 20, ...formatFiltersForRequest(defaultFilters) },
    (param) =>
      getApiInvokeRecordsApi({
        page: param.page,
        pageSize: param.pageSize,
        flow_name: param.flow_name,
        api_key_name: param.api_key_name,
        start_time: param.start_time,
        end_time: param.end_time,
      })
  );
  const [filters, setFilters] = useState<FilterState>(defaultFilters);
  const [current, setCurrent] = useState<ApiInvokeRecord | null>(null);

  const tableData = useMemo(() => (data || []) as ApiInvokeRecord[], [data]);
  const tableTotal = total || tableData.length;

  const handleFilter = () => {
    filterData(formatFiltersForRequest(filters));
  };

  const handleReset = () => {
    const todayFilters = createTodayFilters();
    setFilters(todayFilters);
    filterData(formatFiltersForRequest(todayFilters));
  };

  return (
    <div className="relative">
      <div className="h-[calc(100vh-168px)] overflow-y-auto px-2 py-4 pb-10">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <div className="flex gap-3">
            <Input
              className="w-[200px]"
              placeholder={t("system.apiInvokeApplication")}
              value={filters.flow_name}
              onChange={(e) => setFilters({ ...filters, flow_name: e.target.value })}
            />
            <Input
              className="w-[200px]"
              placeholder={t("system.apiKeyName")}
              value={filters.api_key_name}
              onChange={(e) => setFilters({ ...filters, api_key_name: e.target.value })}
            />
          </div>

          <div className="w-[180px]">
            <DatePicker
              value={filters.start_time}
              showTime
              panelMode="datetime-wheel"
              dateFormat="yyyy-MM-dd HH:mm:ss"
              placeholder={t("system.apiInvokeStartTime")}
              onChange={(value) => setFilters({ ...filters, start_time: value })}
            />
          </div>
          <div className="w-[180px]">
            <DatePicker
              value={filters.end_time}
              showTime
              panelMode="datetime-wheel"
              dateFormat="yyyy-MM-dd HH:mm:ss"
              placeholder={t("system.apiInvokeEndTime")}
              onChange={(value) => setFilters({ ...filters, end_time: value })}
            />
          </div>
          <Button className="px-6" onClick={handleFilter}>
            {t("system.apiInvokeFilter")}
          </Button>
          <Button variant="outline" className="px-6" onClick={handleReset}>
            {t("system.reset")}
          </Button>
        </div>
        <Table className="mb-[50px]">
          <TableHeader>
            <TableRow>
              <TableHead className="w-[220px]">{t("system.apiInvokeApplication")}</TableHead>
              <TableHead className="w-[180px]">{t("system.apiInvokeApiName")}</TableHead>
              <TableHead>{t("system.apiInvokeLatestMessage")}</TableHead>
              <TableHead className="w-[180px]">{t("system.apiInvokeTime")}</TableHead>
              <TableHead className="w-[100px] text-right">{t("operations")}</TableHead>
            </TableRow>
          </TableHeader>

          <TableBody>
            {tableData.map((item) => (
              <TableRow key={item.chat_id}>
                <TableCell className="max-w-[220px] truncate font-medium">
                  {item.flow_name || item.flow_id}
                </TableCell>
                <TableCell className="max-w-[180px] truncate">
                  {item.api_key_name || "-"}
                </TableCell>
                <TableCell className="max-w-[360px] truncate">
                  {getRecordSummary(item)}
                </TableCell>
                <TableCell>{formatTime(item.create_time)}</TableCell>
                <TableCell className="text-right">
                  <Button variant="link" className="px-0" onClick={() => setCurrent(item)}>
                    {t("system.apiKeyView")}
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>

          <TableFooter>
            {!tableData.length && (
              <TableRow>
                <TableCell colSpan={5} className="text-center text-gray-400">
                  {t("system.apiInvokeNoRecords")}
                </TableCell>
              </TableRow>
            )}
          </TableFooter>
        </Table>
      </div>

      <div className="bisheng-table-footer bg-background-login">
        <p className="desc">{t("system.apiInvokeRecords")}</p>
        <AutoPagination
          className="float-right mr-6 w-full justify-end"
          page={page}
          pageSize={pageSize}
          total={tableTotal}
          onChange={(newPage) => setPage(newPage)}
        />
      </div>

      <Dialog
        open={!!current}
        onOpenChange={(open) => {
          if (!open) setCurrent(null);
        }}
      >
        <DialogContent className="sm:max-w-[980px]">
          <DialogHeader>
            <DialogTitle>{t("system.apiInvokeDetail")}</DialogTitle>
          </DialogHeader>
          {current && <ApiInvokeDetail record={current} />}
        </DialogContent>
      </Dialog>
    </div>
  );
}
