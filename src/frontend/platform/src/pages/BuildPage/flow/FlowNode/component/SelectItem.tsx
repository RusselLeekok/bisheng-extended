import { Label } from "@/components/bs-ui/label";
import { Select, SelectContent, SelectGroup, SelectItem as BsSelectItem, SelectTrigger, SelectValue } from "@/components/bs-ui/select";
import { QuestionTooltip } from "@/components/bs-ui/tooltip";
import { useState } from "react";
import { useTranslation } from "react-i18next";

export default function SelectItem({ data, onChange, i18nPrefix }) {
    const [value, setValue] = useState(data.value);
    const { t } = useTranslation('flow');

    return <div className="node-item mb-4" data-key={data.key}>
        <Label className="flex items-center bisheng-label">
            {data.label && t(`${i18nPrefix}label`)}
            {data.help && <QuestionTooltip content={t(`${i18nPrefix}help`)} />}
        </Label>
        <Select value={value} onValueChange={(newValue) => {
            setValue(newValue);
            onChange(newValue);
        }}>
            <SelectTrigger className="mt-2 nodrag">
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                <SelectGroup>
                    {data.options?.map(option => (
                        <BsSelectItem key={option.key} value={option.key}>
                            {option.label === 'true' ? t(`${i18nPrefix}options.${option.key}`) : option.label}
                        </BsSelectItem>
                    ))}
                </SelectGroup>
            </SelectContent>
        </Select>
    </div>
}
