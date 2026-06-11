import { Label } from "@/components/bs-ui/label";
import { QuestionTooltip } from "@/components/bs-ui/tooltip";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import StepNumberInput from "./StepNumberInput";

export default function StepNumberItem({ data, onChange, i18nPrefix }) {
    const { t } = useTranslation('flow');
    const min = data.min ?? 1;
    const [value, setValue] = useState(() => Number.isFinite(Number(data.value)) ? Number(data.value) : min);

    useEffect(() => {
        setValue(Number.isFinite(Number(data.value)) ? Number(data.value) : min);
    }, [data.value, min]);

    const handleChange = (nextValue: number) => {
        setValue(nextValue);
        onChange(nextValue);
    };

    return (
        <div className="node-item mb-4 flex items-center justify-between h-8" data-key={data.key}>
            <Label className="flex items-center text-xs font-semibold whitespace-nowrap">
                {data.label && t(`${i18nPrefix}label`)}
                {data.help && <QuestionTooltip content={t(`${i18nPrefix}help`)} />}
            </Label>
            <StepNumberInput
                min={min}
                max={data.max}
                step={data.step}
                value={value}
                onChange={handleChange}
            />
        </div>
    );
}
