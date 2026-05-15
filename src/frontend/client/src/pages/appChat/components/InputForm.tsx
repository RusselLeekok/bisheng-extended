
import { useRef, useState } from "react";
import { Button } from "~/components";
import MultiSelect from "~/components/ui/MultiSelect";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "~/components/ui/Select";
import { useToastContext } from "~/Providers";
import { useLocalize } from "~/hooks";
import { emitAreaTextEvent, EVENT_TYPE, FileTypes } from "../useAreaText";
import InputComponent from "./InputComponent";
import InputFileComponent from "./InputFileComponent";
import { MessageWarper } from "./MessageBsChoose";

const enum FormItemType {
    Text = 'text',
    File = 'file',
    Select = 'select'
}

interface WorkflowNodeParam {
    /** Unique key */
    key: string;
    /** Optional display */
    label?: string;
    /** type */
    type: string;
    /** value */
    value: any;
    /** placeholder */
    placeholder?: string;
    /** help text */
    help?: string;
    /** tab */
    tab?: string;
    /** required*/
    required?: boolean;
    /**  multiple value */
    multi?: boolean;
    /** Array of options */
    options?: any[];
    /** Text input data type */
    data_type?: string;
    /** Text input default value */
    default_value?: any;
    test?: string,
    hidden?: boolean;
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

const InputForm = ({ data, flow, logo }: { data: WorkflowNodeParam, flow: any }) => {
    const localize = useLocalize()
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

    const { showToast } = useToastContext();
    const submit = () => {
        const valuesObject = {}
        let stringObject = ""
        const errors: string[] = []

        Object.keys(formDataRef.current).forEach((key: string) => {
            const fieldData = formDataRef.current[key]
            const schemaItem = data.value.find(item => item.key === key)
            const required = schemaItem.required
            if (required && !fieldData.value) {
                errors.push(localize('com_ui_required_field', { field: fieldData.label }));
            }
            const parsed = schemaItem.type === FormItemType.Text ? parseTextValue(schemaItem, fieldData.value) : { value: fieldData.value }
            if (parsed.error) errors.push(parsed.error)
            valuesObject[key] = parsed.value
            stringObject += `${fieldData.label}:${fieldData.type === FormItemType.File ? fieldData.fileName : fieldData.value}\n`
        })

        if (errors.length) {
            return showToast({ message: errors.join('\n'), status: 'warning' });
        }
        emitAreaTextEvent({
            action: EVENT_TYPE.FORM_SUBMIT,
            data: valuesObject,
            nodeId: data.node_id,
            message: stringObject
        })
    }

    const [multiVal, setMultiVal] = useState([])
    return <MessageWarper flow={flow} logo={logo}>
        <div className="max-h-[520px] overflow-y-auto space-y-2">
            {
                data.value.map((item, i) => (
                    <div key={item.id} className="w-full text-sm bisheng-label">
                        {item.value}
                        {item.required && <span className="text-red-500">*</span>}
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
                                                flow={flow}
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
                                                    placeholder={localize('com_ui_please_select')}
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
                                                    <SelectContent className="bg-white">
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
                                                placeholder={localize('com_file_current_empty')}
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
            <div className="flex justify-end">
                <Button size="sm" className="h-8 px-4" onClick={submit}>{localize('com_ui_start')}</Button>
            </div>
        </div>
    </MessageWarper>
};

export default InputForm
