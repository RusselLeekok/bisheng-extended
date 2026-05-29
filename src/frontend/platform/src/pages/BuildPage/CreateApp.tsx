import AppAvator, { getAvatorUrl } from "@/components/bs-comp/cardComponent/avatar";
import { LoadIcon } from "@/components/bs-icons/loading";
import { Accordion } from "@/components/bs-ui/accordion";
import { Button } from "@/components/bs-ui/button";
import { Dialog, DialogClose, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/bs-ui/dialog";
import { Input, Textarea } from "@/components/bs-ui/input";
import Avator from "@/components/bs-ui/input/avator";
import { generateUUID } from "@/components/bs-ui/utils";
import AssistantSetting from "@/components/Pro/security/AssistantSetting";
import { locationContext } from "@/contexts/locationContext";
import { readTempsDatabase } from "@/controllers/API";
import { createAssistantsApi } from "@/controllers/API/assistant";
import { getAssistantModelConfig, getLlmDefaultModel } from "@/controllers/API/finetune";
import { copyReportTemplate, createWorkflowApi } from "@/controllers/API/workflow";
import { captureAndAlertRequestErrorHoc } from "@/controllers/request";
import { uploadFileWithProgress } from "@/modals/UploadModal/upload";
import { AppType, AppTypeToNum } from "@/types/app";
import { forwardRef, useContext, useImperativeHandle, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

type ModalProps = {};
type ModalRef = {
    open: (type: string, tempId?: number, data?: { id?: string, logo?: string, type?: AppType }) => void;
    edit: (type: string, appId: string) => void;
};

const CreateApp = forwardRef<ModalRef, ModalProps & { loca?: any }>(
    ({ onSave, loca }, ref) => {
        const [open, setOpen] = useState(false);
        const [formData, setFormData] = useState({
            url: '',
            name: '',
            desc: '',
            workflow_code: '',
            workflow_id: '',
            workflow_code_touched: false,
            assistant_code: '',
            assistant_id: '',
            assistant_code_touched: false,
        });
        const [appType, setType] = useState<AppType>(AppType.ASSISTANT); // assistant or workflow
        const [isEditMode, setIsEditMode] = useState(false); // edit mode
        const [loading, setLoading] = useState(false);
        const { t } = useTranslation('flow');
        const { appConfig } = useContext(locationContext);
        const securityRef = useRef<any>(null);

        const [appId, setAppId] = useState<string>('');
        const [errors, setErrors] = useState<any>({});

        useImperativeHandle(ref, () => ({
            open(type: AppType, tempId?: number) {
                setType(type);
                setIsEditMode(false);
                setFormData({
                    url: '',
                    name: '',
                    desc: AppType.ASSISTANT === type ? `${t('build.example', { ns: 'bs' })}：
${t('build.exampleOne', { ns: 'bs' })}
${t('build.exampleTwo', { ns: 'bs' })}
1. XX
2. XX
3. …` : '',
                });
                setFormData(prev => ({
                    ...prev,
                    workflow_code: '',
                    workflow_id: '',
                    workflow_code_touched: false,
                    assistant_code: '',
                    assistant_id: '',
                    assistant_code_touched: false,
                }));
                if (tempId) {
                    handleSelectTemplate(type, tempId);
                }
                setErrors({});
                setOpen(true);
                tempDataRef.current = null;
                setAppId('');
            },
            edit(type: AppType, flow: any) {
                setType(type);
                setIsEditMode(true);
                fetchDetails(type, flow);
                setErrors({});
                setOpen(true);
                tempDataRef.current = null;
                setAppId(flow.id);
            },
        }));

        const tempDataRef = useRef<any>(null);
        const handleSelectTemplate = async (type: AppType, tempId: number) => {
            const [flow] = await readTempsDatabase('flow', tempId)
            tempDataRef.current = flow;
            setFormData({
                url: flow.logo || '',
                name: `${flow.name}-${generateUUID(5)}`,
                desc: flow.description,
                workflow_code: '',
                workflow_id: '',
                workflow_code_touched: false,
                assistant_code: '',
                assistant_id: '',
                assistant_code_touched: false,
            });
        }

        const fetchDetails = async (type: AppType, flow: any) => {
            setFormData({
                url: flow.logo,
                name: flow.name,
                desc: flow.description,
                workflow_code: type === AppType.FLOW ? flow.workflow_code || flow.process_id || flow.id || '' : '',
                workflow_id: type === AppType.FLOW ? flow.id || '' : '',
                workflow_code_touched: false,
                assistant_code: type === AppType.ASSISTANT ? flow.assistant_code || flow.id || '' : '',
                assistant_id: type === AppType.ASSISTANT ? flow.id || '' : '',
                assistant_code_touched: false,
            });
        };

        const validateField = (name: string, value: string) => {
            switch (name) {
                case 'name':
                    if (value.length > 50) return AppType.ASSISTANT === appType ? t('maxNameLengthAssistant') : t('maxNameLengthWorkflow');
                    return '';
                case 'desc':
                    if (AppType.ASSISTANT === appType && value.length < 20) return t('minDescLengthAssistant');
                    return '';
                default:
                    return '';
            }
        };

        // Handle field change
        const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
            const { name, value } = e.target;
            const error = validateField(name, value);
            setFormData(prev => ({
                ...prev,
                [name]: value,
                ...(name === 'workflow_code' ? { workflow_code_touched: true } : {}),
                ...(name === 'assistant_code' ? { assistant_code_touched: true } : {})
            }));
            setErrors(prev => ({ ...prev, [name]: error }));
        };

        // Validate entire form
        const validateForm = () => {
            const formErrors: any = {};
            let isValid = true;

            Object.keys(formData).forEach(key => {
                if (typeof formData[key] !== 'string') return;
                const error = validateField(key, formData[key]);
                if (error) {
                    formErrors[key] = error;
                    isValid = false;
                }
            });

            setErrors(formErrors);
            return isValid;
        };

        // Handle form submission
        const navigate = useNavigate()
        const handleSubmit = async (e: React.FormEvent) => {
            e.preventDefault();
            const isValid = validateForm();
            if (!isValid) return;

            setLoading(true);
            if (isEditMode) {
                try {
                    const base: any = {
                        name: formData.name,
                        description: formData.desc,
                        logo: formData.url,
                        viewUrl: formData.viewUrl,
                    };
                    if (appType === AppType.FLOW && formData.workflow_code_touched) {
                        const workflowCode = formData.workflow_code.trim();
                        base.workflow_code = workflowCode && workflowCode !== formData.workflow_id ? workflowCode : null;
                    }
                    const res = await onSave?.(base);
                    if (res !== false) {
                        setOpen(false);
                    }
                } finally {
                    setLoading(false);
                }
                return;
            }

            if (tempDataRef.current) {
                if (AppType.FLOW === appType) {
                    for (let i = 0; i < tempDataRef.current.data.nodes.length; i++) {
                        const node = tempDataRef.current.data.nodes[i];
                        await copyReportTemplate(node.data)
                    }

                    const [workflow, assistant] = await Promise.all([getLlmDefaultModel(), getAssistantModelConfig()])
                    const workflowModelId = workflow.model_id;
                    const assistantModelId = assistant.llm_list.find(item => item.default)?.model_id;
                    delete tempDataRef.current.data.source;

                    tempDataRef.current.data.nodes.forEach(node => {
                        if (['rag', 'llm', 'agent', 'qa_retriever'].includes(node.data.type)) {
                            node.data.group_params.forEach(group =>
                                group.params.forEach(param => {
                                    if (param.type === 'bisheng_model') {
                                        param.value = workflowModelId;
                                    } else if (param.type === 'agent_model') {
                                        param.value = assistantModelId;
                                    } else if (param.type === 'knowledge_select_multi' && param.value.type !== 'tmp') {
                                        param.value.value = [];
                                    } else if (param.type === 'qa_select_multi') {
                                        param.value = [];
                                    } else if (param.type === 'add_tool') {
                                        param.value = [];
                                    }
                                })
                            )
                        }
                    })
                    const res = await captureAndAlertRequestErrorHoc(createWorkflowApi(
                        formData.name,
                        formData.desc,
                        formData.url,
                        tempDataRef.current,
                        formData.workflow_code.trim()
                    ));
                    if (res) navigate('/flow/' + (res.workflow_code || res.id));
                }
            } else {
                if (appType === AppType.ASSISTANT) {
                    const res = await captureAndAlertRequestErrorHoc(createAssistantsApi(
                        formData.name,
                        formData.desc,
                        formData.url,
                        formData.assistant_code.trim()
                    ));
                    if (res) {
                        //@ts-ignore
                        window.assistantCreate = true // Mark the created assistant 
                        navigate('/assistant/' + (res.assistant_code || res.id))
                    }
                } else {
                    if (appId) return navigate('/flow/' + appId);
                    const workflow = await captureAndAlertRequestErrorHoc(createWorkflowApi(
                        formData.name,
                        formData.desc,
                        formData.url,
                        undefined,
                        formData.workflow_code.trim()
                    ));
                    if (workflow) {
                        const navigateToFlow = (flow) => navigate(`/flow/${flow.workflow_code || flow.id}`);
                        if (!appConfig.isPro) return navigateToFlow(workflow);

                        setAppId(workflow.id);
                        const securityCreated = await securityRef.current.create(workflow.id);
                        if (securityCreated) navigateToFlow(workflow);
                    }
                }
            }
            setLoading(false);
        };

        const uploadAvator = (file: File) => {
            uploadFileWithProgress(file, (progress) => { }, 'icon').then(res => {
                setFormData(prev => ({ ...prev, url: res.relative_path, viewUrl: res.file_path }));
            });
        };

        const previewAvatar = useMemo(() =>
            getAvatorUrl(formData.viewUrl || formData.url),
            [formData.url, formData.viewUrl]);

        return (
            <Dialog open={open} onOpenChange={setOpen}>
                <DialogContent className="sm:max-w-[625px] bg-background-login">
                    <DialogHeader>
                        <DialogTitle>{isEditMode ? t('edit') : t('create')}{appType === AppType.ASSISTANT ? t('assistant') : t('workflow')}</DialogTitle>
                    </DialogHeader>
                    <div className="flex flex-col mt-2">
                        <div className="mb-6">
                            <label htmlFor="name" className="bisheng-label">
                                {appType === AppType.ASSISTANT ? t('assistantAvatar') : t('workflowAvatar')}
                            </label>
                            <Avator value={previewAvatar} className="mt-3" onChange={uploadAvator}>
                                <AppAvator id={6} flowType={AppTypeToNum[appType]} className="size-8"></AppAvator>
                            </Avator>
                        </div>
                        <div className="mb-6">
                            <label htmlFor="name" className="bisheng-label">
                                {appType === AppType.ASSISTANT ? t('build_assistantName') : t('name')}
                                <span className="bisheng-tip">*</span>
                            </label>
                            <Input
                                id="name"
                                name="name"
                                maxLength={50}
                                showCount
                                placeholder={appType === AppType.ASSISTANT ? t('giveAssistantAName') : t('giveWorkflowAName')}
                                className="mt-3"
                                value={formData.name}
                                onChange={handleChange}
                            />
                            {errors.name && <p className="bisheng-tip mt-1">{errors.name}</p>}
                        </div>
                        {appType === AppType.ASSISTANT && <div className="mb-6">
                            <label htmlFor="assistant_code" className="bisheng-label">
                                助手code
                            </label>
                            <Input
                                id="assistant_code"
                                name="assistant_code"
                                maxLength={128}
                                showCount
                                placeholder="请输入助手code，非必填"
                                className="mt-3"
                                value={formData.assistant_code}
                                onChange={handleChange}
                            />
                            {errors.assistant_code && <p className="bisheng-tip mt-1">{errors.assistant_code}</p>}
                        </div>}
                        {appType === AppType.FLOW && <div className="mb-6">
                            <label htmlFor="workflow_code" className="bisheng-label">
                                流程code
                            </label>
                            <Input
                                id="workflow_code"
                                name="workflow_code"
                                maxLength={128}
                                showCount
                                placeholder="请输入流程code，非必填"
                                className="mt-3"
                                value={formData.workflow_code}
                                onChange={handleChange}
                            />
                            {errors.workflow_code && <p className="bisheng-tip mt-1">{errors.workflow_code}</p>}
                        </div>}
                        {appType === AppType.FLOW && isEditMode && formData.workflow_id && <div className="mb-6">
                            <label htmlFor="workflow_id" className="bisheng-label">
                                流程ID
                            </label>
                            <Input
                                id="workflow_id"
                                name="workflow_id"
                                className="mt-3"
                                value={formData.workflow_id}
                                disabled
                            />
                        </div>}
                        <div className="mb-6">
                            <label htmlFor="desc" className="bisheng-label">
                                {appType === AppType.ASSISTANT ? t('build_roleAndTasks') : t('description')}
                            </label>
                            <Textarea
                                id="desc"
                                name="desc"
                                placeholder={appType === AppType.ASSISTANT ? t('build_forExample') : t('enterWorkflowDescription')}
                                maxLength={appType === AppType.SKILL ? 200 : 1000}
                                className="mt-3 min-h-32 pt-3"
                                value={formData.desc}
                                onChange={handleChange}
                            />
                            {errors.desc && <p className="bisheng-tip mt-1">{errors.desc}</p>}
                        </div>
                    </div>
                    {/* Workflow Security Review */}
                    <div className={isEditMode ? '' : 'hidden'}>
                        {appConfig.isPro && <Accordion type="multiple" className="w-full">
                            <AssistantSetting ref={securityRef} id={appId} type={5} />
                        </Accordion>}
                    </div>
                    <DialogFooter>
                        <DialogClose>
                            <Button variant="outline" className="px-11" type="button" onClick={() => setFormData({ name: '', desc: '', url: '', workflow_code: '', workflow_id: '', workflow_code_touched: false })}>
                                {t('cancel')}
                            </Button>
                        </DialogClose>
                        <Button disabled={!formData.name || loading} type="submit" className="px-11" onClick={handleSubmit}>
                            {loading && <LoadIcon className="mr-2" />}
                            {t(isEditMode ? 'save' : 'create')}
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        );
    });

export default CreateApp;
