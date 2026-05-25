import { Button } from "@/components/bs-ui/button";
import { Dialog, DialogContent, DialogTrigger } from "@/components/bs-ui/dialog";
import { Input, Textarea } from "@/components/bs-ui/input";
import { Label } from "@/components/bs-ui/label";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/bs-ui/select";
import { QuestionTooltip } from "@/components/bs-ui/tooltip";
import Tip from "@/components/bs-ui/tooltip/tip";
import { generateUUID } from "@/components/bs-ui/utils";
import { getAppsApi, getWorkflowVersionDetails } from "@/controllers/API/flow";
import { isVarInFlow } from "@/util/flowUtils";
import { ChevronDown, Expand, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import useFlowStore from "../../flowStore";
import SelectVar from "./SelectVar";
import { getRunnableWorkflowVersion } from "./WorkflowSelectItem";

const emptyParam = () => ({
    id: generateUUID(8),
    key: "",
    type: "ref",
    label: "",
    value: "",
});

const isEmptyValue = (value) => value === undefined || value === null || value === "";

const normalizeParams = (value) => {
    if (!Array.isArray(value) || value.length === 0) return [emptyParam()];
    return value.map((item) => {
        if (typeof item === "string") {
            const [key, ...rest] = item.split("=");
            return {
                ...emptyParam(),
                key: key?.trim() || "",
                type: "input",
                value: rest.join("=").trim(),
            };
        }
        return {
            ...emptyParam(),
            ...item,
            id: item.id || generateUUID(8),
            type: item.type || "input",
        };
    });
};

const getNodeData = (node) => node?.data || node || {};

const getInputTab = (nodeData) => {
    const tab = nodeData?.tab;
    if (typeof tab === "string") return tab;
    return tab?.value || "";
};

const getParamByKey = (nodeData, key) => {
    for (const group of nodeData?.group_params || []) {
        const matched = (group?.params || []).find((param) => param?.key === key);
        if (matched) return matched;
    }
    return null;
};

const parseInputParams = (workflowData) => {
    const rows = [];
    for (const node of workflowData?.nodes || []) {
        const nodeData = getNodeData(node);
        const nodeType = nodeData?.type || node?.type;
        if (nodeType !== "input") continue;

        const tab = getInputTab(nodeData);
        if (tab === "dialog_input") {
            const userInput = getParamByKey(nodeData, "user_input");
            const defaultValue = userInput?.value ?? "";
            rows.push({
                id: generateUUID(8),
                key: "user_input",
                type: "input",
                value: defaultValue,
                label: "",
                input_type: "text",
                required: true,
                default_value: defaultValue,
            });
            continue;
        }

        if (tab === "form_input") {
            const formInput = getParamByKey(nodeData, "form_input");
            const formItems = Array.isArray(formInput?.value) ? formInput.value : [];
            formItems.forEach((formItem) => {
                const key = String(formItem?.key || "").trim();
                if (!key) return;
                const defaultValue = formItem?.type === "text"
                    ? (formItem?.default_value ?? formItem?.value ?? "")
                    : (formItem?.value ?? "");
                rows.push({
                    id: generateUUID(8),
                    key,
                    type: "input",
                    value: defaultValue,
                    label: "",
                    input_type: formItem?.type || "text",
                    required: !!formItem?.required,
                    default_value: defaultValue,
                });
            });
        }
    }
    return rows;
};

const mergeRows = (currentRows, schemaRows) => {
    if (!schemaRows.length) return [emptyParam()];
    const currentMap = {};
    currentRows.forEach((item) => {
        if (item?.key) currentMap[item.key] = item;
    });
    return schemaRows.map((schemaRow) => {
        const current = currentMap[schemaRow.key];
        if (!current) return schemaRow;
        return {
            ...schemaRow,
            id: current.id || schemaRow.id,
            type: current.type || schemaRow.type,
            label: current.label || "",
            value: current.value ?? schemaRow.value,
        };
    });
};

const getSavedRows = (rows) => rows.filter((item) => item.key || item.value || item.label);

const ParamRow = ({ nodeId, item, index, validate, sameKey, varError, onUpdateItem, onDeleteItem }) => {
    const { t } = useTranslation("flow");

    const active = !!(item.key || item.value || item.label || item.input_type);
    const keyError = validate && active && (!item.key || !/^[a-zA-Z_][a-zA-Z0-9_]*$/.test(item.key) || item.key.length > 50 || sameKey === item.key);
    const valueError = validate && item.required && isEmptyValue(item.value);

    const handleTypeChange = (type) => {
        onUpdateItem(index, { ...item, type, label: "", value: "" });
    };

    return (
        <div className="mb-1 flex items-start gap-1">
            <Input
                value={item.key}
                placeholder={t("parameterName")}
                onChange={(event) => onUpdateItem(index, { ...item, key: event.target.value })}
                className={`${keyError && "border-red-500"} h-8`}
            />

            <Select value={item.type} onValueChange={handleTypeChange}>
                <SelectTrigger className="h-8 w-24 max-w-32">
                    <SelectValue placeholder={t("type")} />
                </SelectTrigger>
                <SelectContent>
                    <SelectGroup>
                        <SelectItem value="ref">{t("reference")}</SelectItem>
                        <SelectItem value="input">{t("input")}</SelectItem>
                    </SelectGroup>
                </SelectContent>
            </Select>

            {item.type === "ref" ? (
                <SelectVar
                    nodeId={nodeId}
                    itemKey={item.id}
                    onSelect={(node, variable) => {
                        onUpdateItem(index, {
                            ...item,
                            label: `${node.name}/${variable.label}`,
                            value: `${node.id}.${variable.value}`,
                        });
                    }}
                >
                    <Tip content={item.label} side="top">
                        <div className={`${(valueError || varError) && "border-red-500"} no-drag nowheel group flex h-8 w-full items-center justify-between whitespace-nowrap rounded-md border border-input bg-search-input px-3 py-1 text-sm shadow-sm ring-offset-background focus:outline-none focus:ring-1 focus:ring-ring [&>span]:line-clamp-1 data-[placeholder]:text-gray-400`}>
                            {item.label ? <span>{item.label}</span> : <span className="bisheng-label">{t("value")}</span>}
                            <ChevronDown className="h-5 w-5 min-w-5 opacity-80 group-data-[state=open]:rotate-180" />
                        </div>
                    </Tip>
                </SelectVar>
            ) : (
                <div className="relative w-full nodrag no-drag nowheel">
                    <Textarea
                        value={item.value}
                        placeholder={t("value")}
                        onChange={(event) => onUpdateItem(index, { ...item, value: event.target.value })}
                        showCount={false}
                        rows={1}
                        boxClassName="w-full"
                        className={`${valueError && "border-red-500"} pr-7 min-h-8 resize-y py-1`}
                    />
                    <Dialog>
                        <DialogTrigger asChild>
                            <Button className="text-muted-foreground absolute right-1.5 top-1.5 size-5 h-5 w-5 p-0 hover:text-gray-800" size="icon" variant="ghost">
                                <Expand size={14} />
                            </Button>
                        </DialogTrigger>
                        <DialogContent className="lg:max-w-[620px] translate-x-[-50%]">
                            <div className="flex flex-col gap-2 p-4">
                                <Label className="bisheng-label text-sm">{item.key ? `${t("parameterName")}: ${item.key}` : t("value")}</Label>
                                <Textarea
                                    value={item.value}
                                    placeholder={t("value")}
                                    onChange={(event) => onUpdateItem(index, { ...item, value: event.target.value })}
                                    showCount={false}
                                    className="min-h-[256px] w-full resize-y p-2"
                                />
                            </div>
                        </DialogContent>
                    </Dialog>
                </div>
            )}

            {item.required ? (
                <span className="min-w-5 text-center text-red-500">*</span>
            ) : (
                <Trash2 onClick={() => onDeleteItem(index)} className="min-w-5 cursor-pointer hover:text-red-600" />
            )}
        </div>
    );
};

export default function WorkflowParamsItem({ nodeId, data: paramItem, targetFlowId, targetVersionId, onChange, onValidate, onVarEvent, i18nPrefix }) {
    const { t } = useTranslation("flow");
    const { flow } = useFlowStore();
    const [items, setItems] = useState(() => normalizeParams(paramItem.value));
    const [validate, setValidate] = useState(false);
    const [sameKey, setSameKey] = useState("");
    const [varErrors, setVarErrors] = useState([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [target, setTarget] = useState({ flowId: targetFlowId, versionId: targetVersionId });
    const itemsRef = useRef(items);

    useEffect(() => {
        itemsRef.current = items;
    }, [items]);

    useEffect(() => {
        setTarget({ flowId: targetFlowId, versionId: targetVersionId });
    }, [targetFlowId, targetVersionId]);

    useEffect(() => {
        const handler = (event: any) => {
            if (event?.detail?.nodeId !== nodeId) return;
            setTarget({
                flowId: event.detail.flowId,
                versionId: event.detail.versionId,
            });
        };
        window.addEventListener("workflow-call-target-change", handler);
        return () => window.removeEventListener("workflow-call-target-change", handler);
    }, [nodeId]);

    const updateItems = (newItems) => {
        setItems(newItems);
        onChange(getSavedRows(newItems));
    };

    const handleAddItem = () => updateItems([...items, emptyParam()]);

    const handleUpdateItem = (index, newItem) => {
        updateItems(items.map((item, itemIndex) => itemIndex === index ? newItem : item));
    };

    const handleDeleteItem = (index) => {
        const newItems = items.filter((_, itemIndex) => itemIndex !== index);
        updateItems(newItems.length ? newItems : [emptyParam()]);
    };

    useEffect(() => {
        let cancelled = false;

        const syncInputParams = async () => {
            if (!target?.flowId && !target?.versionId) return;
            setLoading(true);
            setError("");
            try {
                let versionId = target?.versionId;
                if (!versionId && target?.flowId) {
                    const res = await getAppsApi({ page: 1, pageSize: 1000, type: "workflow" });
                    const targetWorkflow = res?.data?.find((item) => String(item.id) === String(target.flowId));
                    versionId = getRunnableWorkflowVersion(targetWorkflow?.version_list || [])?.id;
                }
                if (!versionId) {
                    throw new Error("未找到目标工作流可用版本");
                }
                const versionInfo = await getWorkflowVersionDetails(versionId);
                const workflowData = versionInfo?.data || versionInfo?.workflow_data || versionInfo;
                const schemaRows = parseInputParams(workflowData);
                const mergedRows = mergeRows(itemsRef.current, schemaRows);
                if (cancelled) return;
                updateItems(mergedRows);
            } catch (err) {
                if (cancelled) return;
                console.error("加载子工作流入参失败：", err);
                setError(err?.message || "加载子工作流入参失败");
            } finally {
                if (!cancelled) setLoading(false);
            }
        };

        syncInputParams();

        return () => {
            cancelled = true;
        };
    }, [target?.flowId, target?.versionId]);

    useEffect(() => {
        onValidate(() => {
            setValidate(false);
            setTimeout(() => setValidate(true), 100);

            const activeItems = getSavedRows(items);
            const keys = {};
            for (const item of activeItems) {
                if (!item.key) return t("variableNameCannotBeEmpty");
                if (!/^[a-zA-Z_][a-zA-Z0-9_]*$/.test(item.key)) return t("variableNameInvalid");
                if (item.key.length > 50) return t("variableNameTooLong");
                if (keys[item.key]) {
                    setSameKey(item.key);
                    return t("variableNameDuplicate");
                }
                keys[item.key] = true;
                if (item.required && isEmptyValue(item.value)) return `${item.key} 为必填参数`;
            }
            setSameKey("");
            return false;
        });

        return () => onValidate(() => { });
    }, [items, paramItem.value]);

    useEffect(() => {
        onVarEvent && onVarEvent(() => {
            const nextErrors = [];
            let errorMsg = "";
            getSavedRows(items).forEach((item) => {
                let varError = "";
                if (item.type === "ref" && item.value) {
                    varError = isVarInFlow(nodeId, flow.nodes, item.value, item.label);
                }
                nextErrors.push(!!varError);
                errorMsg = varError || errorMsg;
            });
            setVarErrors(nextErrors);
            return Promise.resolve(errorMsg);
        });
        return () => onVarEvent && onVarEvent(() => { });
    }, [items, flow.nodes]);

    return (
        <div className="node-item mb-4">
            <Label className="flex items-center bisheng-label">
                {paramItem.label && t(`${i18nPrefix}label`)}
                {paramItem.help && <QuestionTooltip content={t(`${i18nPrefix}help`)} />}
            </Label>
            <div className="nowheel mt-2 max-h-80 overflow-y-auto">
                {loading && <div className="mb-2 text-xs text-muted-foreground">正在读取子工作流入参...</div>}
                {error && <div className="mb-2 text-xs text-red-500">{error}</div>}
                {items.map((item, index) => (
                    <ParamRow
                        key={item.id}
                        nodeId={nodeId}
                        item={item}
                        index={index}
                        validate={validate}
                        sameKey={sameKey}
                        varError={varErrors[index]}
                        onUpdateItem={handleUpdateItem}
                        onDeleteItem={handleDeleteItem}
                    />
                ))}
                <Button onClick={handleAddItem} variant="outline" className="mt-2 h-8 border-primary text-primary">
                    {t("addNewInputParameter")}
                </Button>
            </div>
        </div>
    );
}
