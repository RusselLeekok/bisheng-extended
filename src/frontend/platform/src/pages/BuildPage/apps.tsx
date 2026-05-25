import CardComponent from "@/components/bs-comp/cardComponent";
import AppAvator from "@/components/bs-comp/cardComponent/avatar";
import LabelShow from "@/components/bs-comp/cardComponent/LabelShow";
import AppTempSheet from "@/components/bs-comp/sheets/AppTempSheet";
import { AddToIcon } from "@/components/bs-icons/addTo";
import { DelIcon } from "@/components/bs-icons/del";
import { LoadingIcon } from "@/components/bs-icons/loading";
import { MoveOneIcon } from "@/components/bs-icons/moveOne";
import { PlusIcon } from "@/components/bs-icons/plus";
import { SettingIcon } from "@/components/bs-icons/setting";
import { bsConfirm } from "@/components/bs-ui/alertDialog/useConfirm";
import { Badge } from "@/components/bs-ui/badge";
import { Button } from "@/components/bs-ui/button";
import { Checkbox } from "@/components/bs-ui/checkBox";
import { SearchInput } from "@/components/bs-ui/input";
import AutoPagination from "@/components/bs-ui/pagination/autoPagination";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/bs-ui/select";
import SelectSearch from "@/components/bs-ui/select/select";
import { Switch } from "@/components/bs-ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/bs-ui/table";
import { useToast } from "@/components/bs-ui/toast/use-toast";
import { userContext } from "@/contexts/userContext";
import { readTempsDatabase } from "@/controllers/API";
import { changeAssistantStatusApi, deleteAssistantApi } from "@/controllers/API/assistant";
import { deleteFlowFromDatabase, getAppsApi, getFlowApi, saveFlowToDatabase, updataOnlineState } from "@/controllers/API/flow";
import { createWorkflowApi, onlineWorkflow } from "@/controllers/API/workflow";
import { captureAndAlertRequestErrorHoc } from "@/controllers/request";
import { AppNumType, AppType } from "@/types/app";
import { FlowType } from "@/types/flow";
import { normalizeImportedWorkflow } from "@/util/flowUtils";
import { useTable } from "@/util/hook";
import { copyText, generateUUID } from "@/utils";
import { Copy, Download, LayoutGrid, List, Upload, X } from "lucide-react";
import { useContext, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import CreateApp from "./CreateApp";
import { useCreateTemp, useErrorPrompt, useQueryLabels } from "./hook";
import CardSelectVersion from "./skills/CardSelectVersion";
import CreateTemp from "./skills/CreateTemp";

export const SelectType = ({ all = false, defaultValue = 'all', onChange }) => {
    const [value, setValue] = useState<string>(defaultValue)
    const { t } = useTranslation();

    const options: any = [
        { label: t('build.workflow'), value: AppType.FLOW },
        { label: t('build.assistant'), value: AppType.ASSISTANT },
        { label: t('build.skill'), value: AppType.SKILL },
    ];

    if (all) {
        options.unshift({ label: t('build.allAppTypes'), value: 'all' });
    }


    return <Select value={value} onValueChange={(v) => { onChange(v); setValue(v) }}>
        <SelectTrigger className="max-w-32">
            <SelectValue placeholder={t('build.allAppTypes')} />
        </SelectTrigger>
        <SelectContent>
            <SelectGroup>
                {options.map(el => (
                    <SelectItem key={el.value} value={el.value}>{el.label}</SelectItem>
                ))}
            </SelectGroup>
        </SelectContent>
    </Select>
}

const TypeNames = {
    5: AppType.ASSISTANT,
    1: AppType.SKILL,
    10: AppType.FLOW
}

const APP_VIEW_MODE_KEY = 'build_apps_view_mode'
type AppViewMode = 'card' | 'list'

const isValidWorkflowLogoPath = (logo?: string) => {
    return !!logo && /^(icon|workflow)\/[^?#]+\.(jpe?g|png|webp)$/i.test(logo)
}

const normalizeWorkflowLogo = (logo?: string) => {
    const value = logo?.trim()
    if (!value) return ''

    try {
        const url = new URL(value, location.origin)
        const path = url.searchParams.get('path')
        if (path) {
            const decodedPath = decodeURIComponent(path)
            return isValidWorkflowLogoPath(decodedPath) ? decodedPath : ''
        }
    } catch (error) {
        // Keep falling through; legacy exports may store a plain relative path.
    }

    const decodedValue = decodeURIComponent(value)
    if (isValidWorkflowLogoPath(decodedValue)) return decodedValue

    const match = decodedValue.match(/(?:^|\/)((?:icon|workflow)\/[^?#]+\.(?:jpe?g|png|webp))/i)
    return match?.[1] && isValidWorkflowLogoPath(match[1]) ? match[1] : ''
}

const getInitialViewMode = (): AppViewMode => {
    try {
        const viewMode = localStorage.getItem(APP_VIEW_MODE_KEY)
        return viewMode === 'list' ? 'list' : 'card'
    } catch {
        return 'card'
    }
}

export default function apps() {
    const { t, i18n } = useTranslation()
    // useErrorPrompt();

    useEffect(() => {
        i18n.loadNamespaces('flow');
    }, [i18n]);
    const { user } = useContext(userContext);
    const { message } = useToast()
    const navigate = useNavigate()

    const { page, pageSize, data: dataSource, total, loading, setPage, search, reload, refreshData, filterData } = useTable<FlowType>({ pageSize: 14, managed: true }, (param) =>
        getAppsApi(param)
    )
    const [viewMode, setViewMode] = useState<AppViewMode>(getInitialViewMode)
    const [batchSelectMode, setBatchSelectMode] = useState(false)
    const [selectedWorkflowMap, setSelectedWorkflowMap] = useState<Record<string, any>>({})
    const [batchImporting, setBatchImporting] = useState(false)
    const [batchExporting, setBatchExporting] = useState(false)
    const selectedWorkflows = Object.values(selectedWorkflowMap)

    const { open: tempOpen, tempType, flowRef, toggleTempModal } = useCreateTemp()

    const toggleWorkflowSelected = (item: any, checked: boolean | string) => {
        setSelectedWorkflowMap((prev) => {
            const next = { ...prev }
            if (checked) {
                next[item.id] = item
            } else {
                delete next[item.id]
            }
            return next
        })
    }

    const handleViewModeChange = (mode: AppViewMode) => {
        setViewMode(mode)
        try {
            localStorage.setItem(APP_VIEW_MODE_KEY, mode)
        } catch { }
    }

    // on/off line
    const handleCheckedChange = (checked, data) => {
        if (data.flow_type === 1) {
            return captureAndAlertRequestErrorHoc(updataOnlineState(data.id, data, checked).then(res => {
                if (res) {
                    refreshData((item) => item.id === data.id, { status: checked ? 2 : 1 })
                }
                return res
            }))
        } else if (data.flow_type === 5) {
            return captureAndAlertRequestErrorHoc(changeAssistantStatusApi(data.id, checked ? 2 : 1)).then(res => {
                if (res === null) {
                    refreshData((item) => item.id === data.id, { status: checked ? 2 : 1 })
                }
                return res
            })
        } else if (data.flow_type === 10) {
            return captureAndAlertRequestErrorHoc(onlineWorkflow(data, checked ? 2 : 1)).then(res => {
                if (res) {
                    refreshData((item) => item.id === data.id, { status: checked ? 2 : 1 })
                }
                return res
            })
        }
    }

    const typeCnNames = {
        1: t('build.skill'),
        5: t('build.assistant'),
        10: t('build.workflow')
    }

    const handleDelete = (data) => {
        const descMap = {
            1: t('build.confirmDeleteSkill'),
            10: t('build.confirmDeleteFlow'),
            5: t('build.confirmDeleteAssistant')
        }
        bsConfirm({
            desc: descMap[data.flow_type],
            okTxt: t('delete'),
            onOk(next) {
                const promise = data.flow_type == 5 ? deleteAssistantApi(data.id) : deleteFlowFromDatabase(data.id)
                captureAndAlertRequestErrorHoc(promise.then(reload));
                next()
            }
        })
    }

    const { toast } = useToast()
    const handleSetting = (data) => {
        if (!data.write) {
            return toast({ variant: 'warning', description: '无编辑权限' })
        }
        if (data.flow_type === 5) {
            navigate(`/assistant/${data.id}`, { state: { flow: data } })
        } else if (data.flow_type === 1) {
            const vid = data.version_list.find(item => item.is_current === 1)?.id
            navigate(`/build/skill/${data.id}/${vid}`, { state: { flow: data } })
        } else {
            navigate(`/flow/${data.id}`, { state: { flow: data } })
        }
    }

    const createAppModalRef = useRef(null)
    const handleCreateApp = async (type, tempId = 0, item?: any) => {
        if (type === AppType.SKILL) {
            if (!tempId) return navigate('/build/skill')
            // select template
            const [flow] = await readTempsDatabase(type, tempId)

            flow.name = `${flow.name}-${generateUUID(5)}`
            // @ts-ignore
            captureAndAlertRequestErrorHoc(saveFlowToDatabase({ ...flow, id: flow.flow_id }).then((res: any) => {
                res.user_name = user.user_name
                res.write = true
                // setOpen(false)
                navigate(`/build/skill/${res.id}/${res.version_id}`)
            }))
        } else {
            createAppModalRef.current.open(
                type,
                tempId,
                // {
                //     id: item?.id,
                //     logo: item?.logo,
                //     type: TypeNames[item.flow_type]
                // }
            );
        }
    }

    const { selectLabel, setSelectLabel, setSearchKey, filteredOptions, allOptions, refetchLabels } = useQueryLabels(t)
    const handleLabelSearch = (id) => {
        setSelectLabel(allOptions.find(l => l.value === id))
        filterData({ tag_id: id })
    }

    const tempTypeRef = useRef(null)
    const renderCreateCard = () => (
        <AppTempSheet onSelect={handleCreateApp} onCustomCreate={handleCreateApp}>
            <CardComponent<FlowType>
                data={null}
                type='assist'
                title={t('log.createBuild')}
                description={(<>
                    <p><p>{t('build.provideSceneTemplates')}</p></p>
                </>)}
            ></CardComponent>
        </AppTempSheet>
    )

    const renderAppCard = (item: any) => (
        <CardComponent<FlowType>
            key={item.id}
            data={item}
            id={item.id}
            logo={(
                <div className="relative">
                    {batchSelectMode && item.flow_type === AppNumType.FLOW && (
                        <Checkbox
                            className="absolute -left-1 -top-1 z-10 bg-background"
                            checked={!!selectedWorkflowMap[item.id]}
                            onClick={(e) => e.stopPropagation()}
                            onCheckedChange={(checked) => toggleWorkflowSelected(item, checked)}
                        />
                    )}
                    <AppAvator id={item.name} flowType={item.flow_type} url={item.logo} />
                </div>
            )}
            type={TypeNames[item.flow_type]}
            edit
            // edit={item.write}
            title={item.name}
            isAdmin={user.role === 'admin'}
            description={item.description}
            checked={item.status === 2}
            user={item.user_name}
            currentUser={user}
            onClick={() => handleSetting(item)}
            // onSwitchClick={() => {
            //     !item.write && item.status !== 2 && message({
            //         description: t('build.noPermissionToPublish', { type: typeCnNames[item.flow_type] }),
            //         variant: 'warning'
            //     })
            // }}
            onAddTemp={toggleTempModal}
            onCheckedChange={handleCheckedChange}
            onDelete={handleDelete}
            onSetting={(item) => handleSetting(item)}
            headSelecter={(
                // skills
                item.flow_type !== AppNumType.ASSISTANT ? <CardSelectVersion
                    showPop={item.status !== 2}
                    data={item}
                ></CardSelectVersion> : null)}
            labelPannel={
                <LabelShow
                    data={item}
                    user={user}
                    type={item.flow_type}
                    all={filteredOptions}
                    onChange={refetchLabels}>
                </LabelShow>
            }
            footer={
                <Badge className={`absolute py-0 px-1 right-0 bottom-0 rounded-none rounded-br-md  ${item.flow_type === AppNumType.SKILL && 'bg-gray-950'} ${item.flow_type === AppNumType.ASSISTANT && 'bg-[#fdb136]'}`}>
                    {typeCnNames[item.flow_type]}
                </Badge>
            }
        ></CardComponent>
    )

    const renderViewModeButton = (mode: AppViewMode, label: string, icon: React.ReactNode) => (
        <Button
            type="button"
            variant="ghost"
            size="icon"
            title={label}
            aria-label={label}
            className={`h-8 w-8 rounded ${viewMode === mode ? 'bg-primary text-primary-foreground hover:bg-primary/90 hover:text-primary-foreground' : 'hover:bg-gray-50 dark:hover:bg-[#34353A]'}`}
            onClick={() => handleViewModeChange(mode)}
        >
            {icon}
        </Button>
    )

    const getAppResourceId = (item: any) => (
        item.flow_type === AppNumType.SKILL ? '-' : item.id || '-'
    )

    const handleCopyWorkflowId = (e, id: string) => {
        e.stopPropagation()
        copyText(id).then(() => {
            toast({ description: t('build.copySuccess') })
        }).catch(() => {
            toast({ variant: 'warning', description: t('build.copyFailed') })
        })
    }

    const handleBatchExport = async () => {
        if (!selectedWorkflows.length) {
            return toast({ variant: 'warning', description: t('build.selectWorkflowFirst') })
        }

        setBatchExporting(true)
        try {
            const results = await Promise.allSettled(selectedWorkflows.map(async (item: any) => {
                const detail = await getFlowApi(item.id)
                return {
                    id: detail.id,
                    name: detail.name,
                    description: detail.description,
                    logo: normalizeWorkflowLogo(detail.logo || item.logo),
                    source: location.host,
                    data: detail.data || {
                        nodes: detail['nodes'] || [],
                        edges: detail['edges'] || [],
                        viewport: detail['viewport'] || { x: 0, y: 0, zoom: 1 }
                    }
                }
            }))

            const workflows = results
                .filter((result): result is PromiseFulfilledResult<any> => result.status === 'fulfilled')
                .map((result) => result.value)

            if (!workflows.length) {
                return toast({ variant: 'warning', description: t('build.noExportableWorkflows') })
            }

            const jsonString = `data:text/json;charset=utf-8,${encodeURIComponent(JSON.stringify({
                type: 'bisheng.workflow.batch',
                version: 1,
                source: location.host,
                exported_at: new Date().toISOString(),
                workflows
            }, null, 2))}`
            const link = document.createElement('a')
            link.href = jsonString
            link.download = `bisheng-workflows-${Date.now()}.json`
            link.click()

            const failedCount = results.length - workflows.length
            toast({
                description: failedCount
                    ? t('build.batchExportPartialSuccess', { count: workflows.length, failed: failedCount })
                    : t('build.batchExportSuccess', { count: workflows.length })
            })
            setSelectedWorkflowMap({})
            setBatchSelectMode(false)
        } finally {
            setBatchExporting(false)
        }
    }

    const handleBatchImport = () => {
        const input = document.createElement('input')
        input.type = 'file'
        input.accept = '.json'
        input.multiple = true

        input.onchange = async (e: Event) => {
            const files = Array.from((e.target as HTMLInputElement).files || [])
            if (!files.length) return

            setBatchImporting(true)
            let successCount = 0
            let failCount = 0
            let flowIndex = 0

            try {
                for (const file of files) {
                    try {
                        const raw = JSON.parse(await file.text())
                        const workflows = raw?.type === 'bisheng.workflow.batch' ? raw.workflows : [raw]
                        if (!Array.isArray(workflows)) {
                            throw new Error('Invalid workflow batch file')
                        }

                        for (const workflow of workflows) {
                            try {
                                flowIndex += 1
                                const workflowData = workflow.data?.nodes ? workflow.data : workflow
                                const normalized = await normalizeImportedWorkflow({
                                    ...workflowData,
                                    source: workflow.source || raw.source
                                })
                                const baseName = workflow.name || workflowData.name || t('build.workflowDefaultName')
                                const importName = `${baseName}-${Date.now().toString().slice(-6)}`
                                const logo = normalizeWorkflowLogo(workflow.logo || workflowData.logo)
                                await createWorkflowApi(importName, workflow.description || workflowData.description || '', logo, {
                                    data: normalized
                                })
                                successCount += 1
                            } catch (error) {
                                failCount += 1
                                console.error('Batch import workflow failed:', error)
                            }
                        }
                    } catch (error) {
                        failCount += 1
                        console.error('Batch import file failed:', error)
                    }
                }

                toast({ description: t('build.batchImportComplete', { success: successCount, failed: failCount }) })
                reload()
            } finally {
                setBatchImporting(false)
            }
        }

        input.click()
    }

    const renderAppList = () => (
        <div className="mt-6 pb-20 min-w-[980px]">
            <Table>
                <TableHeader>
                    <TableRow>
                        {batchSelectMode && <TableHead className="w-[44px]"></TableHead>}
                        <TableHead className="w-[280px]">{t('build.appName')}</TableHead>
                        <TableHead className="w-[100px]">{t('build.appType')}</TableHead>
                        <TableHead className="w-[260px]">{t('build.workflow')}ID/{t('build.assistant')}ID</TableHead>
                        <TableHead className="w-[140px]">{t('skills.createdBy')}</TableHead>
                        <TableHead className="w-[120px]">{t('chat.allLabels')}</TableHead>
                        <TableHead className="w-[150px]">{t('build.version')}</TableHead>
                        <TableHead className="w-[110px]">{t('build.status')}</TableHead>
                        <TableHead className="w-[140px] text-right pr-5">{t('operations')}</TableHead>
                    </TableRow>
                </TableHeader>
                <TableBody>
                    <TableRow>
                        <TableCell colSpan={batchSelectMode ? 9 : 8}>
                            <AppTempSheet onSelect={handleCreateApp} onCustomCreate={handleCreateApp}>
                                <Button variant="ghost" className="gap-2">
                                    <PlusIcon />
                                    {t('log.createBuild')}
                                </Button>
                            </AppTempSheet>
                        </TableCell>
                    </TableRow>
                    {dataSource.map((item: any) => (
                        <TableRow key={item.id} className="cursor-pointer" onClick={() => handleSetting(item)}>
                            {batchSelectMode && (
                                <TableCell onClick={(e) => e.stopPropagation()}>
                                    {item.flow_type === AppNumType.FLOW && (
                                        <Checkbox
                                            checked={!!selectedWorkflowMap[item.id]}
                                            onCheckedChange={(checked) => toggleWorkflowSelected(item, checked)}
                                        />
                                    )}
                                </TableCell>
                            )}
                            <TableCell className="font-medium">
                                <div className="flex items-center gap-3">
                                    <AppAvator id={item.name} flowType={item.flow_type} url={item.logo} />
                                    <span className="max-w-[220px] truncate" title={item.name}>{item.name}</span>
                                </div>
                            </TableCell>
                            <TableCell>
                                <Badge className={`py-0 px-1 rounded ${item.flow_type === AppNumType.SKILL && 'bg-gray-950'} ${item.flow_type === AppNumType.ASSISTANT && 'bg-[#fdb136]'}`}>
                                    {typeCnNames[item.flow_type]}
                                </Badge>
                            </TableCell>
                            <TableCell>
                                <div className="flex max-w-[260px] items-center gap-1">
                                    <span className="block max-w-[220px] truncate" title={getAppResourceId(item)}>{getAppResourceId(item)}</span>
                                    {item.flow_type === AppNumType.FLOW && item.id && <Button
                                        variant="ghost"
                                        size="icon"
                                        title={t('build.copyWorkflowId')}
                                        aria-label={t('build.copyWorkflowId')}
                                        className="h-7 w-7 shrink-0"
                                        onClick={(e) => handleCopyWorkflowId(e, item.id)}
                                    >
                                        <Copy className="h-3.5 w-3.5" />
                                    </Button>}
                                </div>
                            </TableCell>
                            <TableCell>{item.user_name || '-'}</TableCell>
                            <TableCell className="w-[120px] max-w-[120px]" onClick={(e) => e.stopPropagation()}>
                                <div className="max-w-[110px]">
                                    <LabelShow
                                        data={item}
                                        user={user}
                                        type={item.flow_type}
                                        all={filteredOptions}
                                        onChange={refetchLabels}>
                                    </LabelShow>
                                </div>
                            </TableCell>
                            <TableCell onClick={(e) => e.stopPropagation()}>
                                {item.flow_type !== AppNumType.ASSISTANT ? <CardSelectVersion
                                    showPop={item.status !== 2}
                                    data={item}
                                ></CardSelectVersion> : '-'}
                            </TableCell>
                            <TableCell onClick={(e) => e.stopPropagation()}>
                                <Switch
                                    checked={item.status === 2}
                                    className={i18n.language === 'ja' ? 'w-20' : 'w-12'}
                                    // @ts-ignore
                                    texts={[t('skills.online'), t('skills.offline')]}
                                    onCheckedChange={(b) => handleCheckedChange(b, item)}
                                ></Switch>
                            </TableCell>
                            <TableCell onClick={(e) => e.stopPropagation()}>
                                <div className="flex justify-end gap-1">
                                    <Button variant="ghost" size="icon" title={t('edit')} aria-label={t('edit')} onClick={() => handleSetting(item)}>
                                        <SettingIcon />
                                    </Button>
                                    {user.role === 'admin' && item.flow_type !== AppNumType.ASSISTANT && <Button variant="ghost" size="icon" title={t('build.manageAppTemplates')} aria-label={t('build.manageAppTemplates')} onClick={() => toggleTempModal(item)}>
                                        <AddToIcon />
                                    </Button>}
                                    {item.status !== 2 && <Button variant="ghost" size="icon" title={t('delete')} aria-label={t('delete')} onClick={() => handleDelete(item)}>
                                        <DelIcon />
                                    </Button>}
                                </div>
                            </TableCell>
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
        </div>
    )

    return <div className="h-full relative">
        <div className="px-10 py-10 h-full overflow-y-scroll scrollbar-hide relative bg-background-main border-t">
            <div className="flex gap-4">
                <SearchInput className="w-64" placeholder={t('build.searchApp')} onChange={(e) => search(e.target.value)}></SearchInput>
                <SelectType all onChange={(v) => {
                    tempTypeRef.current = v
                    filterData({ type: v })
                }} />
                <SelectSearch
                    value={!selectLabel.value ? '' : selectLabel.value}
                    options={allOptions}
                    selectPlaceholder={t('chat.allLabels')}
                    inputPlaceholder={t('chat.searchLabels')}
                    selectClass="w-52"
                    onOpenChange={() => setSearchKey('')}
                    onChange={(e) => setSearchKey(e.target.value)}
                    onValueChange={handleLabelSearch}>
                </SelectSearch>
                <div className="ml-auto flex items-center gap-3">
                    <Button variant="outline" className="gap-2" disabled={batchImporting} onClick={handleBatchImport}>
                        <Upload className="h-4 w-4" />
                        {batchImporting ? t('build.importing') : t('build.batchImport')}
                    </Button>
                    {batchSelectMode ? (
                        <>
                            <span className="text-sm text-muted-foreground whitespace-nowrap">{t('build.selectedWorkflows', { count: selectedWorkflows.length })}</span>
                            <Button className="gap-2" disabled={batchExporting || !selectedWorkflows.length} onClick={handleBatchExport}>
                                <Download className="h-4 w-4" />
                                {batchExporting ? t('build.exporting') : t('build.exportSelected')}
                            </Button>
                            <Button
                                variant="ghost"
                                size="icon"
                                title={t('build.cancelSelection')}
                                aria-label={t('build.cancelSelection')}
                                onClick={() => {
                                    setBatchSelectMode(false)
                                    setSelectedWorkflowMap({})
                                }}
                            >
                                <X className="h-4 w-4" />
                            </Button>
                        </>
                    ) : (
                        <Button variant="outline" className="gap-2" onClick={() => setBatchSelectMode(true)}>
                            <Download className="h-4 w-4" />
                            {t('build.batchExport')}
                        </Button>
                    )}
                    <div className="flex items-center rounded-md bg-background-new p-1">
                        {renderViewModeButton('card', 'Card view', <LayoutGrid className="h-4 w-4" />)}
                        {renderViewModeButton('list', 'List view', <List className="h-4 w-4" />)}
                    </div>
                    {user.role === 'admin' && <Button
                        variant="ghost"
                        className="hover:bg-gray-50 flex gap-2 dark:hover:bg-[#34353A]"
                        onClick={() => navigate(`/build/temps/${tempTypeRef.current && tempTypeRef.current !== AppType.ALL ? tempTypeRef.current : AppType.FLOW}`)}
                    ><MoveOneIcon className="dark:text-slate-50" />{t('build.manageAppTemplates')}</Button>}
                </div>
            </div>
            {/* list */}
            {
                loading
                    ? <div className="absolute w-full h-full top-0 left-0 flex justify-center items-center z-10 bg-[rgba(255,255,255,0.6)] dark:bg-blur-shared">
                        <LoadingIcon />
                    </div>
                    : viewMode === 'card' ? <div className="mt-6 flex gap-2 flex-wrap pb-20 min-w-[980px]">
                        {renderCreateCard()}
                        {dataSource.map((item: any) => renderAppCard(item))}
                    </div> : renderAppList()
            }
        </div>
        {/* add template */}
        <CreateTemp flow={flowRef.current} type={tempType} open={tempOpen} setOpen={() => toggleTempModal()} onCreated={() => { }} ></CreateTemp>
        {/* footer */}
        <div className="flex justify-between absolute bottom-0 left-0 w-full bg-background-main h-16 items-center px-10">
            <p className="text-sm text-muted-foreground break-keep">{t('build.manageYourApplications')}</p>
            <AutoPagination className="m-0 w-auto justify-end" page={page} pageSize={pageSize} total={total} onChange={setPage}></AutoPagination>
        </div>
        {/* create flow&assistant */}
        <CreateApp ref={createAppModalRef} />
    </div>
};
