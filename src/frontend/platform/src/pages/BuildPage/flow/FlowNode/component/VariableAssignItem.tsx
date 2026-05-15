import { Button } from "@/components/bs-ui/button";
import { Input } from "@/components/bs-ui/input";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/bs-ui/select";
import Tip from "@/components/bs-ui/tooltip/tip";
import { generateUUID } from "@/components/bs-ui/utils";
import { isVarInFlow } from "@/util/flowUtils";
import { ChevronDown, Equal, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import useFlowStore from "../../flowStore";
import SelectVar from "./SelectVar";

const emptyAssignment = () => ({
    id: generateUUID(8),
    left_var: "",
    left_label: "",
    left_type: "",
    right_value_type: "ref",
    right_value: "",
    right_label: "",
    right_type: "",
});

const normalizeType = (type?: string) => {
    const typeMap = {
        str: "string",
        text: "string",
        select: "string",
    };
    return typeMap[type] || type || "string";
};

const inferVariableType = (flowNodes, variableKey: string) => {
    if (!variableKey || !flowNodes?.length) return "";
    const [targetNodeId, targetVariable] = variableKey.split(".", 2);
    const targetNode = flowNodes.find((node) => node.id === targetNodeId);
    if (!targetNode?.data || !targetVariable) return "";

    const [paramKey, nestedKey] = targetVariable.split("#", 2);
    for (const group of targetNode.data.group_params || []) {
        for (const param of group.params || []) {
            if (param.key === "custom_variables" && paramKey === "custom_variables") {
                const variable = param.value?.find((one) => one.key === nestedKey);
                return normalizeType(variable?.type);
            }
            if (param.key === "preset_question" && paramKey === "preset_question") {
                return "string";
            }
            if (param.type === "code_output") {
                const variable = param.value?.find((one) => one.key === paramKey);
                if (variable) return normalizeType(variable.type);
            }
            if ((param.type === "var" && Array.isArray(param.value)) || param.type === "user_question") {
                const variable = param.value?.find((one) => one.key === paramKey);
                if (variable) return normalizeType(variable.type);
            }
            if (param.type === "form") {
                const variable = param.value?.find((one) => [one.key, one.file_content, one.file_path, one.image_file].includes(paramKey));
                if (variable) {
                    if (paramKey === variable.file_path || paramKey === variable.image_file) return "list";
                    if (paramKey === variable.file_content) return "string";
                    return normalizeType(variable.data_type || variable.type);
                }
            }
            if (param.key === paramKey) {
                if (param.type === "var" || param.type === "var_textarea" || param.type === "textarea") return "string";
                if (param.type === "input_list" || param.type === "form") return "object";
                return normalizeType(param.data_type || param.type);
            }
        }
    }
    return "";
};

const AssignmentRow = ({ nodeId, item, index, required, varErrors, onUpdateItem, onDeleteItem }) => {
    const { t } = useTranslation("flow");
    const { flow } = useFlowStore();
    const [leftError, rightError] = varErrors || [false, false];

    const handleTypeChange = (newType) => {
        onUpdateItem(index, {
            ...item,
            right_value_type: newType,
            right_value: "",
            right_label: "",
            right_type: "",
        });
    };

    return (
        <div className="flex gap-1 items-center mb-1">
            <SelectVar
                className="max-w-40"
                nodeId={nodeId}
                itemKey={item.id}
                onSelect={(node, variable) => {
                    const leftVar = `${node.id}.${variable.value}`;
                    onUpdateItem(index, {
                        ...item,
                        left_label: `${node.name}/${variable.label}`,
                        left_var: leftVar,
                        left_type: inferVariableType(flow.nodes, leftVar),
                    });
                }}
            >
                <Tip content={item.left_label} side="top">
                    <div className={`${(required && !item.left_label || leftError) && "border-red-500"} no-drag nowheel group flex h-8 w-full items-center justify-between whitespace-nowrap rounded-md border border-input bg-search-input px-3 py-1 text-sm shadow-sm ring-offset-background placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring disabled:cursor-not-allowed disabled:opacity-50 [&>span]:line-clamp-1 data-[placeholder]:text-gray-400`}>
                        {item.left_label ? <span>{item.left_label}</span> : <span className="text-gray-400">{t("selectVariable")}</span>}
                        <ChevronDown className="h-5 w-5 min-w-5 opacity-80 group-data-[state=open]:rotate-180" />
                    </div>
                </Tip>
            </SelectVar>

            <Equal className="size-4 min-w-4 text-muted-foreground" />

            <Select value={item.right_value_type} onValueChange={handleTypeChange}>
                <SelectTrigger className="max-w-28 w-20 h-8">
                    <SelectValue placeholder={t("selectType")} />
                </SelectTrigger>
                <SelectContent>
                    <SelectGroup>
                        <SelectItem value="ref">{t("reference")}</SelectItem>
                        <SelectItem value="input">{t("input")}</SelectItem>
                    </SelectGroup>
                </SelectContent>
            </Select>

            {item.right_value_type === "ref" ? (
                <SelectVar
                    className="max-w-40"
                    nodeId={nodeId}
                    itemKey={item.id}
                    onSelect={(node, variable) => {
                        const rightVar = `${node.id}.${variable.value}`;
                        onUpdateItem(index, {
                            ...item,
                            right_label: `${node.name}/${variable.label}`,
                            right_value: rightVar,
                            right_type: inferVariableType(flow.nodes, rightVar),
                        });
                    }}
                >
                    <Tip content={item.right_label} side="top">
                        <div className={`${(required && !item.right_label || rightError) && "border-red-500"} no-drag nowheel group flex h-8 w-full items-center justify-between whitespace-nowrap rounded-md border border-input bg-search-input px-3 py-1 text-sm shadow-sm ring-offset-background placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring disabled:cursor-not-allowed disabled:opacity-50 [&>span]:line-clamp-1 data-[placeholder]:text-gray-400`}>
                            {item.right_label ? <span>{item.right_label}</span> : <span className="text-gray-400">{t("selectVariable")}</span>}
                            <ChevronDown className="h-5 w-5 min-w-5 opacity-80 group-data-[state=open]:rotate-180" />
                        </div>
                    </Tip>
                </SelectVar>
            ) : (
                <Input
                    value={item.right_value}
                    placeholder={t("inputValuePlaceholder")}
                    onChange={(event) => onUpdateItem(index, { ...item, right_value: event.target.value })}
                    className={`${required && item.right_value === "" && "border-red-500"} h-8`}
                />
            )}

            <Trash2 onClick={() => onDeleteItem(index)} className="size-5 min-w-5 hover:text-red-600 cursor-pointer" />
        </div>
    );
};

export default function VariableAssignItem({ nodeId, data: paramItem, onChange, onValidate, onVarEvent }) {
    const { t } = useTranslation("flow");
    const { flow } = useFlowStore();
    const [value, setValue] = useState(() => paramItem.value?.length ? paramItem.value : [emptyAssignment()]);
    const [required, setRequired] = useState(false);
    const [varErrors, setVarErrors] = useState([]);

    const updateValue = (newValue) => {
        setValue(newValue);
        onChange(newValue);
    };

    const handleAddItem = () => updateValue([...value, emptyAssignment()]);

    const handleUpdateItem = (index, newItem) => {
        const newValue = value.map((item, itemIndex) => itemIndex === index ? newItem : item);
        updateValue(newValue);
    };

    const handleDeleteItem = (index) => {
        const newValue = value.filter((_, itemIndex) => itemIndex !== index);
        updateValue(newValue.length ? newValue : [emptyAssignment()]);
    };

    useEffect(() => {
        onValidate(() => {
            setRequired(false);
            setTimeout(() => setRequired(true), 100);
            const invalid = paramItem.value.some((item) => {
                if (!item.left_var) return true;
                if (item.right_value_type === "ref") return !item.right_value;
                return item.right_value === "";
            });
            return invalid ? t("assignmentCannotBeEmpty") : false;
        });

        return () => onValidate(() => { });
    }, [paramItem.value]);

    const validateVarAvailable = () => {
        const newVarErrors = [];
        let errorMsg = "";
        value.forEach((item) => {
            const leftError = isVarInFlow(nodeId, flow.nodes, item.left_var, item.left_label);
            let rightError = "";
            if (item.right_value_type === "ref") {
                rightError = isVarInFlow(nodeId, flow.nodes, item.right_value, item.right_label);
            }
            errorMsg = rightError || leftError || errorMsg;
            newVarErrors.push([!!leftError, !!rightError]);
        });
        setVarErrors(newVarErrors);
        return Promise.resolve(errorMsg);
    };

    useEffect(() => {
        onVarEvent && onVarEvent(validateVarAvailable);
        return () => onVarEvent && onVarEvent(() => { });
    }, [paramItem, value]);

    return (
        <div className="nowheel max-h-80 overflow-y-auto">
            {value.map((item, index) => (
                <AssignmentRow
                    key={item.id}
                    nodeId={nodeId}
                    item={item}
                    index={index}
                    required={required}
                    varErrors={varErrors[index]}
                    onUpdateItem={handleUpdateItem}
                    onDeleteItem={handleDeleteItem}
                />
            ))}
            <Button onClick={handleAddItem} variant="outline" className="border-primary text-primary mt-2 h-8">
                {t("addAssignment")}
            </Button>
        </div>
    );
}
