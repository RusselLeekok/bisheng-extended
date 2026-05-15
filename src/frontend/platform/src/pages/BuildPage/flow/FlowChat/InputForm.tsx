import { Button } from "@/components/bs-ui/button";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/bs-ui/select";
import MultiSelect from "@/components/bs-ui/select/multi";
import { useToast } from "@/components/bs-ui/toast/use-toast";
import InputComponent from "@/components/inputComponent";
import InputFileComponent from "@/components/inputFileComponent";
import { WorkflowNodeParam } from "@/types/flow";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { FileTypes } from "./ChatInput";

const enum FormItemType {
    Text = 'text',
    File = 'file',
    Select = 'select'
}

const formatDefaultTextValue = (value) => {
    if (value === undefined || value === null) return '';
    return typeof value === 'string' ? value : JSON.stringify(value);
};

const normalizeJsonText = (value) => String(value)
    .replace(/[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000\ufeff]/g, ' ')
    .replace(/[\u200b-\u200d]/g, '');

const parseJsonValue = (value) => {
    try {
        return JSON.parse(value);
    } catch {
        return JSON.parse(normalizeJsonText(value));
    }
};

const parseTextValue = (item, value) => {
    const dataType = item.data_type || 'string';
    if (value === '' || value === undefined || value === null) return { value };
    const textValue = String(value).trim();

    if (dataType === 'int') {
        if (!/^-?\d+$/.test(textValue)) return { error: `${item.value} 请输入整数` };
        return { value: Number.parseInt(textValue, 10) };
    }
    if (dataType === 'float') {
        const numberValue = Number(textValue);
        if (!Number.isFinite(numberValue)) return { error: `${item.value} 请输入有效数字` };
        return { value: numberValue };
    }
    if (dataType === 'bool') {
        const boolText = textValue.toLowerCase();
        if (boolText === 'true' || boolText === '1') return { value: true };
        if (boolText === 'false' || boolText === '0') return { value: false };
        return { error: `${item.value} 请输入 true/false/1/0` };
    }
    if (dataType === 'object') {
        try {
            const objectValue = parseJsonValue(value);
            if (!objectValue || Array.isArray(objectValue) || typeof objectValue !== 'object') {
                return { error: `${item.value} 请输入 JSON 对象` };
            }
            return { value: objectValue };
        } catch {
            return { error: `${item.value} 请输入合法 JSON 对象` };
        }
    }
    if (dataType === 'list') {
        try {
            const listValue = parseJsonValue(value);
            if (!Array.isArray(listValue)) {
                return { error: `${item.value} 请输入 JSON 数组` };
            }
            return { value: listValue };
        } catch {
            return { error: `${item.value} 请输入合法 JSON 数组` };
        }
    }
    return { value };
};

const getTextInputNormalizer = (item) => {
    const dataType = item.data_type || 'string';
    if (dataType === 'int') {
        return (nextValue: string, previousValue: string) => (/^-?\d*$/.test(nextValue) ? nextValue : previousValue);
    }
    if (dataType === 'float') {
        return (nextValue: string, previousValue: string) => (/^-?\d*(\.\d*)?$/.test(nextValue) ? nextValue : previousValue);
    }
    if (dataType === 'bool') {
        return (nextValue: string, previousValue: string) => {
            const lowerValue = nextValue.toLowerCase();
            const validValues = ['true', 'false', '1', '0'];
            return validValues.some((value) => value.startsWith(lowerValue)) ? lowerValue : previousValue;
        };
    }
    return undefined;
};

const InputForm = ({ data }: { data: WorkflowNodeParam }) => {
    const { t } = useTranslation()

    const formDataRef = useRef(data.value.reduce((map, item) => {
        const value = item.type === FormItemType.Text ? formatDefaultTextValue(item.default_value) : ''
        map[item.key] = { key: item.key, type: item.type, label: item.value, fileName: '', value }
        return map
    }, {}))

    const handleChange = (item, value) => {
        if (item.type === FormItemType.File) {
            formDataRef.current[item.key].value = Array.isArray(value) ? value : [value]
        } else {
            formDataRef.current[item.key].value = value
        }
    }

    const updataFileName = (item, fileName) => {
        formDataRef.current[item.key].fileName = fileName
    }

    const { message } = useToast()
    const submit = () => {
        const valuesObject = {}
        let stringObject = ""
        const errors = []

        Object.keys(formDataRef.current).forEach((key: string) => {
            const fieldData = formDataRef.current[key]
            const schemaItem = data.value.find(item => item.key === key)
            const required = schemaItem.required
            if (required && !fieldData.value) {
                errors.push(t('report.requiredField', { label: fieldData.label }));
            }
            const parsed = schemaItem.type === FormItemType.Text ? parseTextValue(schemaItem, fieldData.value) : { value: fieldData.value }
            if (parsed.error) errors.push(parsed.error)
            valuesObject[key] = parsed.value
            stringObject += `${fieldData.label}:${fieldData.type === FormItemType.File ? fieldData.fileName : fieldData.value}\n`
        })

        if (errors.length) {
            return message({
                description: errors,
                variant: 'warning'
            })
        }
        const myEvent = new CustomEvent('inputFormEvent', {
            detail: {
                data: valuesObject,
                msg: stringObject
            }
        });
        document.dispatchEvent(myEvent);
    }

    const [multiVal, setMultiVal] = useState([])
    return <div className="flex w-full">
        <div className="max-w-[90%] min-w-96">
            <div className="min-h-8 px-6 py-4 rounded-2xl bg-[#F5F6F8] dark:bg-[#313336]">
                {
                    data.value.map((item, i) => (
                        <div key={item.id} className="w-full text-sm bisheng-label">
                            {item.required && <span className="text-red-500">*</span>}
                            {item.value}
                            {/* <span className="text-status-red">{item.required ? " *" : ""}</span> */}
                            <div className="mb-2">
                                {(() => {
                                    switch (item.type) {
                                        case FormItemType.Text:
                                            return (
                                                <InputComponent
                                                    type="textarea"
                                                    password={false}
                                                    maxLength={10000}
                                                    value={formatDefaultTextValue(item.default_value)}
                                                    normalizeValue={getTextInputNormalizer(item)}
                                                    onChange={(val) => handleChange(item, val)}
                                                />
                                            )
                                        case FormItemType.Select:
                                            return (
                                                item.multiple ?
                                                    <MultiSelect
                                                        multiple
                                                        className={''}
                                                        value={multiVal[item.key] || []}
                                                        options={
                                                            item.options.map(el => ({
                                                                label: el.text,
                                                                value: el.text
                                                            }))
                                                        }
                                                        placeholder={'请选择'}
                                                        onChange={(v) => {
                                                            setMultiVal(prev => ({ ...prev, [item.key]: v }));
                                                            handleChange(item, v.join(','))
                                                        }}
                                                    >
                                                        {/* {children?.(reload)} */}
                                                    </MultiSelect>
                                                    : <Select onValueChange={(val) => handleChange(item, val)}>
                                                        <SelectTrigger>
                                                            <SelectValue placeholder="" />
                                                        </SelectTrigger>
                                                        <SelectContent>
                                                            <SelectGroup>
                                                                {item.options.map(el => (
                                                                    <SelectItem key={el.text} value={el.text}>
                                                                        {el.text}
                                                                    </SelectItem>
                                                                ))}
                                                            </SelectGroup>
                                                        </SelectContent>
                                                    </Select>
                                            )
                                        case FormItemType.File:
                                            return (
                                                <InputFileComponent
                                                    isSSO
                                                    disabled={false}
                                                    placeholder={t('report.fileRequired')}
                                                    value={''}
                                                    multiple={item.multiple}
                                                    onChange={(name) => updataFileName(item, name)}
                                                    // fileTypes={FileTypes[item.file_type.toUpperCase()]}
                                                    suffixes={FileTypes[item.file_type.toUpperCase()]}
                                                    onFileChange={(val) => handleChange(item, val)}
                                                />
                                            )
                                        default:
                                            return null
                                    }
                                })()}
                            </div>
                        </div>
                    ))
                }
                <Button size="sm" className="w-full" onClick={submit}>{t('report.start')}</Button>
            </div>
        </div>
    </div>
};

export default InputForm
