import { Label } from "@/components/bs-ui/label";
import { Select, SelectContent, SelectGroup, SelectItem as BsSelectItem, SelectTrigger, SelectValue } from "@/components/bs-ui/select";
import { QuestionTooltip } from "@/components/bs-ui/tooltip";
import { getAppsApi } from "@/controllers/API/flow";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router-dom";

export const getRunnableWorkflowVersion = (versionList: any[] = []) => {
    if (!Array.isArray(versionList) || versionList.length === 0) return null;
    const current = versionList.find((version) => Number(version?.is_current) === 1);
    if (current) return current;
    return [...versionList].sort((a, b) => {
        const aTime = new Date(a?.update_time || a?.create_time || 0).getTime();
        const bTime = new Date(b?.update_time || b?.create_time || 0).getTime();
        if (aTime !== bTime) return bTime - aTime;
        return Number(b?.id || 0) - Number(a?.id || 0);
    })[0];
};

export default function WorkflowSelectItem({ data, onChange, onSelect, i18nPrefix }) {
    const { id: currentFlowId } = useParams();
    const [value, setValue] = useState(data.value);
    const [options, setOptions] = useState<any[]>([]);
    const { t } = useTranslation('flow');

    useEffect(() => {
        // 加载当前组织中所有可访问的工作流列表
        getAppsApi({
            page: 1,
            pageSize: 1000,
            type: 'workflow'
        }).then(res => {
            if (res && res.data) {
                // 过滤掉当前工作流，防止自调用
                const filteredData = res.data.filter((item: any) => String(item.id) !== String(currentFlowId));
                // 转换为 key, label 的选项格式
                const opts = filteredData.map((item: any) => ({
                    key: item.id,
                    label: item.name,
                    version_list: item.version_list || [],
                    runnable_version: getRunnableWorkflowVersion(item.version_list || []),
                }));
                setOptions(opts);
            }
        }).catch(err => {
            console.error("加载工作流列表失败：", err);
        });
    }, [currentFlowId]);

    return (
        <div className="node-item mb-4" data-key={data.key}>
            <Label className="flex items-center bisheng-label">
                {data.required && <span className="text-red-500 mr-1">*</span>}
                {data.label && t(`${i18nPrefix}label`)}
                {data.help && <QuestionTooltip content={t(`${i18nPrefix}help`)} />}
            </Label>
            <Select value={value} onValueChange={(newValue) => {
                setValue(newValue);
                onChange(newValue);
                onSelect && onSelect(options.find((option) => String(option.key) === String(newValue)));
            }}>
                <SelectTrigger className="mt-2 nodrag">
                    <SelectValue placeholder={(data.placeholder && t(`${i18nPrefix}placeholder`)) || '请选择工作流'} />
                </SelectTrigger>
                <SelectContent className="nodrag">
                    <SelectGroup>
                        {options.map(option => (
                            <BsSelectItem key={option.key} value={option.key}>
                                {option.label}
                            </BsSelectItem>
                        ))}
                    </SelectGroup>
                </SelectContent>
            </Select>
        </div>
    );
}
