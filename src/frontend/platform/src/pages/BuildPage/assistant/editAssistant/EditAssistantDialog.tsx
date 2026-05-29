import AppAvator, { getAvatorUrl } from "@/components/bs-comp/cardComponent/avatar";
import { Button } from "@/components/bs-ui/button";
import { DialogClose, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/bs-ui/dialog";
import { Input, Textarea } from "@/components/bs-ui/input";
import Avator from "@/components/bs-ui/input/avator";
import { useToast } from "@/components/bs-ui/toast/use-toast";
import { uploadFileWithProgress } from "@/modals/UploadModal/upload";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

export default function EditAssistantDialog({ logo, viewLogo, name, desc, assistantCode, assistantId, onSave, loca }) {

    const { t } = useTranslation()
    // State for form fields
    const [formData, setFormData] = useState({
        logo: '',
        name: '',
        desc: '',
        assistant_code: '',
        assistant_id: '',
        assistant_code_touched: false
    });

    useEffect(() => {
        setFormData({
            logo,
            name,
            desc,
            viewLogo,
            assistant_code: assistantCode || assistantId || '',
            assistant_id: assistantId || '',
            assistant_code_touched: false
        })
    }, [logo, name, desc, viewLogo, assistantCode, assistantId])
    // console.log(formData, name, desc);

    // State for errors
    const [errors, setErrors] = useState<any>({});

    // Validate form fields
    const validateField = (name, value) => {
        switch (name) {
            case 'name':
                if (!value) return t('build.nameRequired');
                if (value.length > 50) return t('build.nameMaxLength');
                return '';
            case 'desc':
                if (value.length > 1000) return t('build.descMaxLength');
                return '';
            case 'assistant_code':
                if (value.length > 128) return '助手ID最多128个字符';
                return '';
            default:
                return '';
        }
    };

    // Handle field change
    const handleChange = (e) => {
        const { name, value } = e.target;
        const error = validateField(name, value);

        setFormData(prev => ({
            ...prev,
            [name]: value,
            ...(name === 'assistant_code' ? { assistant_code_touched: true } : {})
        }));
        setErrors(prev => ({ ...prev, [name]: error }));
    };

    // Validate entire form
    const validateForm = () => {
        const formErrors = {};
        let isValid = true;

        Object.keys(formData).forEach(key => {
            const error = validateField(key, formData[key]);
            if (error) {
                formErrors[key] = error;
                isValid = false;
            }
        });

        setErrors(formErrors);
        return isValid;
    };

    const { message, toast } = useToast()
    // Handle form submission
    const handleSubmit = (e) => {
        e.preventDefault();
        const isValid = validateForm();
        // console.log('Form data:', errors);
        if (!isValid) return toast({
            title: t('prompt'),
            variant: 'error',
            description: Object.keys(errors).map(key => errors[key]),
        })

        const submitData: any = { ...formData }
        if (formData.assistant_code_touched) {
            const assistantCode = formData.assistant_code.trim()
            submitData.assistant_code = assistantCode && assistantCode !== formData.assistant_id ? assistantCode : null
        } else {
            delete submitData.assistant_code
        }
        delete submitData.assistant_id
        delete submitData.assistant_code_touched
        onSave(submitData)
    };

    const uploadAvator = (file) => {
        uploadFileWithProgress(file, (progress) => { }, 'icon').then(res => {
            setFormData(prev => ({ ...prev, logo: res.relative_path, viewLogo: res.file_path }));
        })
    }

    const previewAvatar = useMemo(() =>
        getAvatorUrl(formData.viewLogo || formData.logo),
        [formData.logo, formData.viewLogo])

    return <DialogContent className="sm:max-w-[625px] bg-background-login">
        <DialogHeader>
            <DialogTitle>{t('build.editAssistant')}</DialogTitle>
        </DialogHeader>
        <div className="flex flex-col gap-8 py-6">
            <div className="">
                <label htmlFor="name" className="bisheng-label">{t('build.assistantAvatar')}<span className="bisheng-tip">*</span></label>
                <Avator
                    value={previewAvatar}
                    className="mt-2"
                    onChange={uploadAvator}
                >
                    <AppAvator id={6} flowType={5} className="size-9"></AppAvator>
                </Avator>

                {errors.name && <p className="bisheng-tip mt-1">{errors.name}</p>}
            </div>
            <div className="">
                <label htmlFor="name" className="bisheng-label">{t('build.assistantName')}<span className="bisheng-tip">*</span></label>
                <Input
                    id="name"
                    name="name"
                    placeholder={t('build.enterName')}
                    maxLength={50}
                    showCount
                    className="mt-2"
                    value={formData.name}
                    onChange={handleChange}
                />
                {errors.name && <p className="bisheng-tip mt-1">{errors.name}</p>}
            </div>
            <div className="">
                <label htmlFor="assistant_code" className="bisheng-label">助手code</label>
                <Input
                    id="assistant_code"
                    name="assistant_code"
                    placeholder="请输入助手code，非必填"
                    maxLength={128}
                    showCount
                    className="mt-2"
                    value={formData.assistant_code}
                    onChange={handleChange}
                />
                {errors.assistant_code && <p className="bisheng-tip mt-1">{errors.assistant_code}</p>}
            </div>
            {formData.assistant_id && <div className="">
                <label htmlFor="assistant_id" className="bisheng-label">助手ID</label>
                <Input
                    id="assistant_id"
                    name="assistant_id"
                    className="mt-2"
                    value={formData.assistant_id}
                    disabled
                />
            </div>}
            <div className="">
                <label htmlFor="desc" className="bisheng-label">{t('build.assistantDesc')}</label>
                <Textarea
                    id="desc"
                    name="desc"
                    placeholder={t('build.enterDesc')}
                    maxLength={1000}
                    className="mt-2"
                    value={formData.desc}
                    onChange={handleChange}
                />
                {errors.desc && <p className="bisheng-tip mt-1">{errors.desc}</p>}
            </div>
        </div>
        <DialogFooter>
            <DialogClose>
                <Button variant="outline" className="px-11" type="button">{t('build.cancel')}</Button>
            </DialogClose>
            <Button type="submit" className="px-11" onClick={handleSubmit}>{t('build.confirm')}</Button>
        </DialogFooter>
    </DialogContent>
};

