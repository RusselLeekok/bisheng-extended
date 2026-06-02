import { Button } from "@/components/bs-ui/button";
import { Input } from "@/components/bs-ui/input";
import { Label } from "@/components/bs-ui/label";
import { generateUUID } from "@/components/bs-ui/utils";
import { Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { CustomHandle } from "..";
import VarInput from "./VarInput";

const createClass = () => ({
    id: `class_${generateUUID(8)}`,
    label: "",
    description: "",
});

export default function QuestionClassifierItem({ node, data: paramItem, onChange, onValidate, i18nPrefix }) {
    const { t } = useTranslation('flow');
    const [classes, setClasses] = useState(() => {
        return Array.isArray(paramItem.value) && paramItem.value.length ? paramItem.value : [createClass()];
    });
    const [required, setRequired] = useState(false);

    const updateClasses = (next) => {
        setClasses(next);
        onChange(next);
    };

    const handleAdd = () => {
        setRequired(false);
        updateClasses([...classes, createClass()]);
    };

    const handleDelete = (id) => {
        if (classes.length <= 1) return;
        updateClasses(classes.filter(item => item.id !== id));
    };

    const handleUpdate = (id, key, value) => {
        updateClasses(classes.map(item => item.id === id ? { ...item, [key]: value } : item));
    };

    useEffect(() => {
        onValidate(() => {
            setRequired(false);
            setTimeout(() => setRequired(true), 100);
            if (!paramItem.value?.length) return t('questionClassifierClassesCannotBeEmpty');
            const invalid = paramItem.value.some(item => !item.label?.trim() || !item.description?.trim());
            return invalid ? t('questionClassifierClassesCannotBeEmpty') : false;
        });
        return () => onValidate(() => { });
    }, [paramItem.value]);

    return (
        <div className="space-y-3 nodrag">
            <Label className="bisheng-label">{t(`${i18nPrefix}label`)}</Label>
            {classes.map((item, index) => (
                <div className="relative group rounded-md border bg-background p-3 pr-8" key={item.id}>
                    <div className="space-y-2">
                        <div className="text-xs text-muted-foreground">
                            {`${t('questionClassifierClass')} ${index + 1}`}
                        </div>
                        <Input
                            value={item.label}
                            placeholder={t('questionClassifierClassLabelPlaceholder')}
                            className={`${required && !item.label?.trim() ? 'border-red-500' : ''} h-8`}
                            onChange={(event) => handleUpdate(item.id, 'label', event.target.value)}
                        />
                        <VarInput
                            nodeId={node.id}
                            itemKey={paramItem.key}
                            paramItem={paramItem}
                            label={t('questionClassifierClassDescLabel')}
                            placeholder={t('questionClassifierClassDescPlaceholder')}
                            error={required && !item.description?.trim()}
                            value={item.description}
                            onChange={(val) => handleUpdate(item.id, 'description', val)}
                        />
                    </div>
                    {classes.length > 1 && (
                        <Trash2
                            size={16}
                            onClick={() => handleDelete(item.id)}
                            className="absolute right-2 top-2 cursor-pointer opacity-0 hover:text-red-600 group-hover:opacity-100"
                        />
                    )}
                    <CustomHandle id={item.id} node={node} className="top-[42px] -right-[30px]" />
                </div>
            ))}
            <div className="relative">
                <p className="mt-2 mb-1 text-sm font-bold">{t('else')}</p>
                <p className="text-xs text-muted-foreground mb-3">{t('questionClassifierElseTip')}</p>
                <CustomHandle node={node} className="top-[12px] -right-[30px]" />
            </div>
            <Button onClick={handleAdd} variant="outline" className="border-primary text-primary mt-1 h-8">
                + {t('questionClassifierAddClass')}
            </Button>
        </div>
    );
}
