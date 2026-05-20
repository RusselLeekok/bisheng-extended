import { bsConfirm } from "@/components/bs-ui/alertDialog/useConfirm"
import { Button } from "@/components/bs-ui/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/bs-ui/dialog"
import { Input, Textarea } from "@/components/bs-ui/input"
import { Label } from "@/components/bs-ui/label"
import { Popover, PopoverClose, PopoverContent, PopoverTrigger } from "@/components/bs-ui/popover"
import { RadioGroup, RadioGroupItem } from "@/components/bs-ui/radio"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/bs-ui/select"
import { Sheet, SheetContent, SheetFooter, SheetHeader, SheetTitle } from "@/components/bs-ui/sheet"
import { Switch } from "@/components/bs-ui/switch"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/bs-ui/table"
import { useToast } from "@/components/bs-ui/toast/use-toast"
import { QuestionTooltip } from "@/components/bs-ui/tooltip"
import { userContext } from "@/contexts/userContext"
import { createTool, deleteTool, downloadToolSchema, previewOpenApiTool, testToolApi, updateTool } from "@/controllers/API/tools"
import { captureAndAlertRequestErrorHoc } from "@/controllers/request"
import { ChevronDown, ChevronRight, Plus, Trash2 } from "lucide-react"
import { forwardRef, useContext, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react"
import { useTranslation } from "react-i18next"

type HttpMethod = "get" | "post" | "put" | "delete"
type ParamIn = "query" | "path" | "body"
type FieldType = "string" | "integer" | "number" | "boolean" | "object" | "array"
type TestStatus = "idle" | "success" | "failed"

interface ApiParam {
    id: string
    label: string
    name: string
    in: ParamIn
    type: FieldType
    required: boolean
    description: string
}

interface ToolFormState {
    toolName: string
    selectedToolTypeId: number | null
    toolCode: string
    method: HttpMethod
    serverHost: string
    path: string
    description: string
    authType: string
    apiKey: string
    authMethod: "none" | "apikey"
    apiLocation: "query" | "header"
    parameter: string
    schemaContent: string
    advancedMode: boolean
}

interface TestDialogProps {
    tool: any
    formState: any
}

const emptySchema = JSON.stringify({
    openapi: "3.1.0",
    info: {
        title: "Untitled",
        description: "Your OpenAPI specification",
        version: "v1.0.0"
    },
    servers: [{ url: "" }],
    paths: {},
    components: { schemas: {} }
}, null, 2)

const formData: ToolFormState = {
    toolName: "",
    selectedToolTypeId: null,
    toolCode: "",
    method: "get",
    serverHost: "",
    path: "",
    description: "",
    authType: "basic",
    apiKey: "",
    authMethod: "none",
    apiLocation: "query",
    parameter: "",
    schemaContent: emptySchema,
    advancedMode: false
}

const fieldTypes: FieldType[] = ["string", "integer", "number", "boolean", "object", "array"]
const paramLocations: ParamIn[] = ["query", "path", "body"]
const steps = ["基础信息", "入参/出参", "测试并保存"]

export const TestDialog = forwardRef<{
    open: (item, tool, formState, onDone?: (success: boolean) => void) => void
}, TestDialogProps>((props: any, ref) => {
    const { t } = useTranslation()
    const [testShow, setTestShow] = useState(false)
    const [apiData, setApiData] = useState<any>({})
    const toolRef = useRef<any>({})
    const onDoneRef = useRef<(success: boolean) => void>()

    const formRef = useRef<{
        values: Record<string, string>
        rules: Record<string, boolean>
        state?: any
    }>({ values: {}, rules: {} })

    useImperativeHandle(ref, () => ({
        open: (item, tool, formState, onDone) => {
            toolRef.current = tool
            onDoneRef.current = onDone
            formRef.current.state = formState
            setResult("")
            setApiData(item)
            setTestShow(true)
            item.api_params.forEach(param => {
                formRef.current.values[param.name] = ""
                formRef.current.rules[param.name] = param.required
            })
        }
    }))

    useEffect(() => {
        if (!testShow) {
            formRef.current.values = {}
            formRef.current.rules = {}
        }
    }, [testShow])

    const { message } = useToast()
    const [loading, setLoading] = useState(false)
    const [result, setResult] = useState("")

    const handleTest = async () => {
        const errors = []
        Object.keys(formRef.current.values).forEach(key => {
            if (formRef.current.rules[key] && formRef.current.values[key] === "") {
                errors.push(key + t("report.isRequired"))
            }
        })
        if (errors.length > 0) {
            return message({ description: errors, variant: "warning" })
        }

        setLoading(true)
        const { server_host, children, auth_method, auth_type, parameter_name } = toolRef.current
        const apiExtra = children.find(el => el.name === apiData.name)?.extra
        const parsedExtra = parseExtra(apiExtra)
        const state = formRef.current.state || {}
        const authMethod = state.authMethod === "apikey" ? 1 : auth_method
        const authType = state.authType || auth_type
        const apiKey = state.apiKey ?? toolRef.current.api_key
        const apiLocation = state.apiLocation || toolRef.current.api_location || "query"
        const parameter = state.parameter || parameter_name
        const apiServerHost = parsedExtra.server_host || state.serverHost || server_host

        const res = await captureAndAlertRequestErrorHoc(testToolApi({
            server_host: apiServerHost,
            extra: apiExtra,
            auth_method: authMethod,
            auth_type: authType,
            api_key: apiKey,
            request_params: formRef.current.values,
            api_location: apiLocation,
            parameter_name: parameter
        }))
        if (res !== false && res !== undefined && res !== null) {
            setResult(typeof res === "string" ? res : JSON.stringify(res, null, 2))
            onDoneRef.current?.(true)
        } else {
            onDoneRef.current?.(false)
        }
        setLoading(false)
    }

    return <Dialog open={testShow} onOpenChange={setTestShow}>
        <DialogContent className="sm:max-w-[625px]">
            <DialogHeader>
                <DialogTitle>{apiData.name}</DialogTitle>
            </DialogHeader>
            {testShow && <div className="flex flex-col gap-8 py-6">
                <div className="max-h-[600px] overflow-y-auto scrollbar-hide">
                    <label className="bisheng-label">{t("test.parametersAndValues")}</label>
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead className="w-[160px]">{t("test.parameter")}</TableHead>
                                <TableHead>{t("test.value")}</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {apiData.api_params.map((param) =>
                                <TableRow key={param.name}>
                                    <TableCell>{param.name}{param.required && <span className="text-red-500">*</span>}</TableCell>
                                    <TableCell>
                                        <Input
                                            placeholder={param.description || `请输入 ${param.name} (${param.type})`}
                                            onChange={(e) => {
                                                formRef.current.values[param.name] = e.target.value
                                            }}
                                        />
                                    </TableCell>
                                </TableRow>
                            )}
                            {apiData.api_params.length === 0 && <TableRow>
                                <TableCell colSpan={2}>None</TableCell>
                            </TableRow>}
                        </TableBody>
                    </Table>
                </div>
                <Button onClick={handleTest} disabled={loading}>{t("test.test")}</Button>
                <div>
                    <label className="bisheng-label">{t("test.result")}</label>
                    <Textarea value={result} placeholder={t("test.outResultPlaceholder")} readOnly className="mt-2 min-h-28" />
                </div>
            </div>}
        </DialogContent>
    </Dialog>
})

const EditTool = forwardRef((props: any, ref) => {
    const { t } = useTranslation()
    const { message } = useToast()
    const { user } = useContext(userContext)

    const [editShow, setShow] = useState(false)
    const [delShow, setDelShow] = useState(false)
    const [step, setStep] = useState(1)
    const [formState, setFormState] = useState<ToolFormState>({ ...formData })
    const [requestParams, setRequestParams] = useState<ApiParam[]>([])
    const [responseParams, setResponseParams] = useState<ApiParam[]>([])
    const [tableData, setTableData] = useApiTableData()
    const [isSelf, setIsSelf] = useState(false)
    const [isWrite, setIsWrite] = useState(false)
    const [advancedOpen, setAdvancedOpen] = useState(false)
    const [previewing, setPreviewing] = useState(false)
    const [testStatus, setTestStatus] = useState<TestStatus>("idle")
    const [functionSelectShow, setFunctionSelectShow] = useState(false)
    const [functionSelectTool, setFunctionSelectTool] = useState<any>(null)
    const [selectedEditFunctionName, setSelectedEditFunctionName] = useState("")
    const schemaUrl = useRef("")
    const fromDataRef = useRef<any>({})
    const originalToolRef = useRef<any>({})
    const testDialogRef = useRef(null)

    const isAdvancedOnly = formState.advancedMode
    const existingApiTools = useMemo(() => {
        return (props.existingTools || []).filter((tool) => tool?.is_preset === 0)
    }, [props.existingTools])
    const selectedExistingTool = useMemo(() => {
        if (delShow) return null
        if (formState.selectedToolTypeId) {
            return existingApiTools.find((tool) => tool.id === formState.selectedToolTypeId) || null
        }
        return existingApiTools.find((tool) => tool.name === formState.toolName.trim()) || null
    }, [delShow, existingApiTools, formState.selectedToolTypeId, formState.toolName])

    const setEditShow = (show) => {
        if (!show) {
            resetState()
        }
        setShow(show)
    }

    useImperativeHandle(ref, () => ({
        open: () => {
            resetState()
            setEditShow(true)
            setDelShow(false)
        },
        edit: (tool) => {
            if (tool?.is_preset === 0 && (tool.children || []).length > 1) {
                resetState()
                setFunctionSelectTool(tool)
                setFunctionSelectShow(true)
                return
            }
            startEdit(tool, tool?.children?.[0]?.name)
        }
    }))

    const startEdit = (tool, functionName = "") => {
        if (!tool) return
        setFunctionSelectShow(false)
        setFunctionSelectTool(null)
        setSelectedEditFunctionName(functionName)
        originalToolRef.current = tool
        fromDataRef.current = tool
        const parsed = parseToolToForm(tool, functionName)
        setFormState(parsed.formState)
        setRequestParams(parsed.requestParams)
        setResponseParams(parsed.responseParams)
        setIsSelf(tool.user_id === user.user_id)
        setIsWrite(tool.write)
        setEditShow(true)
        setDelShow(true)
        setTableData(parsed.previewChildren || tool.children)
        setAdvancedOpen(parsed.formState.advancedMode)
    }

    const resetState = () => {
        setFormState({ ...formData })
        setRequestParams([])
        setResponseParams([])
        setTableData([])
        setStep(1)
        setAdvancedOpen(false)
        setPreviewing(false)
        setTestStatus("idle")
        fromDataRef.current = {}
        originalToolRef.current = {}
        setSelectedEditFunctionName("")
        setFunctionSelectTool(null)
        setFunctionSelectShow(false)
        schemaUrl.current = ""
    }

    const updateForm = (patch: Partial<ToolFormState>) => {
        setFormState(prev => ({ ...prev, ...patch }))
        setTestStatus("idle")
    }

    const handleSelectToolName = (name: string) => {
        const selected = existingApiTools.find((tool) => tool.name === name)
        if (!selected) {
            updateForm({ toolName: name, selectedToolTypeId: null })
            return
        }
        updateForm({
            toolName: selected.name,
            selectedToolTypeId: selected.id,
            serverHost: selected.server_host || formState.serverHost,
            description: selected.description || formState.description,
            authMethod: selected.auth_method === 1 ? "apikey" : "none",
            authType: selected.auth_type || formState.authType,
            apiKey: selected.api_key || formState.apiKey,
            apiLocation: selected.api_location || formState.apiLocation,
            parameter: selected.parameter_name || formState.parameter
        })
    }

    const addParam = (kind: "request" | "response") => {
        const row: ApiParam = {
            id: `${Date.now()}_${Math.random()}`,
            label: "",
            name: "",
            in: kind === "request"
                ? (formState.method === "get" || formState.method === "delete" ? "query" : "body")
                : "body",
            type: "string",
            required: kind === "request",
            description: ""
        }
        kind === "request"
            ? setRequestParams(prev => [...prev, row])
            : setResponseParams(prev => [...prev, row])
        setTestStatus("idle")
    }

    const updateParam = (kind: "request" | "response", id: string, patch: Partial<ApiParam>) => {
        const updater = (rows: ApiParam[]) => rows.map(row => {
            if (row.id !== id) return row
            const next = { ...row, ...patch }
            if (next.in === "path") next.required = true
            return next
        })
        kind === "request" ? setRequestParams(updater) : setResponseParams(updater)
        setTestStatus("idle")
    }

    const deleteParam = (kind: "request" | "response", id: string) => {
        kind === "request"
            ? setRequestParams(prev => prev.filter(row => row.id !== id))
            : setResponseParams(prev => prev.filter(row => row.id !== id))
        setTestStatus("idle")
    }

    const validateBase = () => {
        const errors = []
        if (!formState.toolName.trim()) errors.push("工具类型不能为空")
        if (!formState.toolCode.trim()) errors.push("功能不能为空")
        if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(formState.toolCode.trim())) errors.push("功能只能包含字母、数字、下划线，且不能以数字开头")
        if (selectedExistingTool?.children?.some((tool) => tool.name === formState.toolCode.trim())) {
            errors.push("功能已在该工具类型下存在")
        }
        if (delShow && selectedEditFunctionName) {
            const duplicated = (originalToolRef.current.children || []).some((tool) => (
                tool.name !== selectedEditFunctionName && tool.name === formState.toolCode.trim()
            ))
            if (duplicated) errors.push("功能已在该工具类型下存在")
        }
        if (!formState.serverHost.trim()) errors.push("请求 host 不能为空")
        if (!/^https?:\/\//.test(formState.serverHost.trim())) errors.push("请求 host 必须以 http:// 或 https:// 开头")
        if (!formState.path.trim()) errors.push("请求路径不能为空")
        if (formState.authMethod === "apikey") {
            if (!formState.apiKey?.trim()) errors.push(t("tools.apiKeyCannotBeEmpty"))
            if (formState.authType === "custom" && !formState.parameter.trim()) errors.push(t("tools.parameterNameCannotBeEmpty"))
        }
        return errors
    }

    const syncPathParams = () => {
        let currentPath = formState.path.trim()
        let queryParamsToAdd: ApiParam[] = []

        // 1. 如果路径包含 '?' 查询参数，自动分割并解析 Query 参数
        if (currentPath.includes("?")) {
            const parts = currentPath.split("?")
            const cleanPath = parts[0]
            const queryString = parts[1]
            currentPath = cleanPath
            updateForm({ path: cleanPath })

            const searchParams = new URLSearchParams(queryString)
            searchParams.forEach((val, key) => {
                if (key.trim()) {
                    queryParamsToAdd.push({
                        id: `${Date.now()}_query_${key.trim()}_${Math.random()}`,
                        label: key.trim(),
                        name: key.trim(),
                        in: "query",
                        type: "string",
                        required: false,
                        description: `示例值: ${val}`
                    })
                }
            })
        }

        // 2. 匹配路径中的 {占位符}
        const pathNames = Array.from(currentPath.matchAll(/\{([^}]+)\}/g)).map(match => match[1].trim())

        // 3. 同步路径参数，移除失效的，保留并自动修正有效的
        let updatedParams = requestParams.filter(param => {
            if (param.in === "path") {
                return pathNames.includes(param.name)
            }
            return true
        })

        pathNames.forEach(name => {
            const existingIndex = updatedParams.findIndex(param => param.name === name)
            if (existingIndex > -1) {
                updatedParams[existingIndex] = {
                    ...updatedParams[existingIndex],
                    in: "path",
                    required: true
                }
            } else {
                updatedParams.push({
                    id: `${Date.now()}_path_${name}_${Math.random()}`,
                    label: name,
                    name: name,
                    in: "path",
                    type: "string",
                    required: true,
                    description: ""
                })
            }
        })

        // 4. 追加自动解析的 query 参数
        queryParamsToAdd.forEach(queryParam => {
            const alreadyExists = updatedParams.some(param => param.name === queryParam.name)
            if (!alreadyExists) {
                updatedParams.push(queryParam)
            }
        })

        setRequestParams(updatedParams)
    }

    const validateParams = () => {
        const errors = []
        const names = new Set()
        requestParams.forEach((param, index) => {
            if (!param.name.trim()) errors.push(`第 ${index + 1} 个入参字段不能为空`)
            if (names.has(param.name)) errors.push(`入参字段 ${param.name} 重复`)
            names.add(param.name)
        })
        responseParams.forEach((param, index) => {
            if (!param.name.trim()) errors.push(`第 ${index + 1} 个出参字段不能为空`)
        })
        return errors
    }

    const showErrors = (errors) => {
        if (errors.length > 0) {
            message({ description: errors, variant: "warning" })
            return true
        }
        return false
    }

    const handleNext = async () => {
        if (step === 1) {
            syncPathParams()
            if (showErrors(validateBase())) return
        }
        if (step === 2 && showErrors(validateParams())) return
        if (step === 2) {
            const ok = await handlePreview()
            if (!ok) return
        }
        setStep(prev => Math.min(prev + 1, 3))
    }

    const previewPayload = () => ({
        tool_name: formState.toolName.trim(),
        tool_code: formState.toolCode.trim(),
        description: formState.description.trim(),
        method: formState.method,
        server_host: formState.serverHost.trim(),
        path: formState.path.trim(),
        auth_method: formState.authMethod === "apikey" ? 1 : 0,
        auth_type: formState.authType,
        api_location: formState.apiLocation,
        parameter_name: formState.parameter.trim(),
        request_params: requestParams.map(({ id, ...item }) => item),
        response_params: responseParams.map(({ id, ...item }) => ({ ...item, in: "body" as const, required: false }))
    })

    const handlePreview = async () => {
        if (isAdvancedOnly) return handleParseSchema(formState.schemaContent)
        if (showErrors([...validateBase(), ...validateParams()])) return false
        setPreviewing(true)
        const res = await captureAndAlertRequestErrorHoc(previewOpenApiTool(previewPayload()))
        setPreviewing(false)
        if (!res) return false
        mergeToolType(res)
        return true
    }

    const mergeToolType = (toolType) => {
        fromDataRef.current = { ...toolType, id: fromDataRef.current.id }
        setFormState(prev => ({
            ...prev,
            schemaContent: toolType.openapi_schema,
            authMethod: toolType.auth_method === 1 ? "apikey" : "none",
            authType: toolType.auth_type || prev.authType,
            apiLocation: toolType.api_location || prev.apiLocation,
            parameter: toolType.parameter_name || prev.parameter,
            serverHost: toolType.server_host || prev.serverHost
        }))
        setTableData(toolType.children || [])
        setTestStatus("idle")
    }

    const handleParseSchema = async (schemaContent) => {
        if (!schemaContent?.trim()) {
            message({ description: t("tools.schemaCannotBeEmpty"), variant: "warning" })
            return false
        }
        setPreviewing(true)
        const res = await captureAndAlertRequestErrorHoc(downloadToolSchema({ file_content: schemaContent }))
        setPreviewing(false)
        if (!res) return false
        mergeToolType(res)
        setFormState(prev => ({
            ...prev,
            toolName: res.name || prev.toolName,
            description: res.description || prev.description,
            advancedMode: (res.children || []).length !== 1 || prev.advancedMode
        }))
        if ((res.children || []).length === 1) {
            const parsed = parseToolToForm({ ...res, children: res.children })
            setRequestParams(parsed.requestParams)
            setResponseParams(parsed.responseParams)
            setFormState(prev => ({ ...prev, ...parsed.formState, advancedMode: prev.advancedMode }))
        }
        return true
    }

    const handleImportSchema = () => {
        captureAndAlertRequestErrorHoc(downloadToolSchema({ download_url: schemaUrl.current })).then(res => {
            schemaUrl.current = ""
            if (!res) return
            mergeToolType(res)
            setFormState(prev => ({
                ...prev,
                toolName: res.name || prev.toolName,
                description: res.description || prev.description,
                schemaContent: res.openapi_schema,
                advancedMode: (res.children || []).length !== 1
            }))
            if ((res.children || []).length === 1) {
                const parsed = parseToolToForm({ ...res, children: res.children })
                setRequestParams(parsed.requestParams)
                setResponseParams(parsed.responseParams)
                setFormState(prev => ({ ...prev, ...parsed.formState, advancedMode: (res.children || []).length !== 1 }))
            }
            setAdvancedOpen(true)
            setStep(3)
        })
    }

    const handleSelectTemplate = (key = "") => {
        const file_content = key ? Example[key] : formState.schemaContent
        file_content && handleParseSchema(file_content)
        setAdvancedOpen(true)
    }

    const handleSave = async () => {
        if (isAdvancedOnly) {
            const ok = await handleParseSchema(formState.schemaContent)
            if (!ok) return
        } else if (tableData.length === 0) {
            const ok = await handlePreview()
            if (!ok) return
        }

        const errors = []
        if (!formState.toolName) errors.push(t("tools.toolNameCannotBeEmpty"))
        if (!formState.schemaContent) errors.push(t("tools.schemaCannotBeEmpty"))
        if (formState.authMethod === "apikey") {
            if (!formState.apiKey?.trim()) errors.push(t("tools.apiKeyCannotBeEmpty"))
            if (formState.apiKey.length > 1000) errors.push(t("tools.apiKeyMaxLengthExceeded"))
            if (formState.authType === "custom" && !formState.parameter) errors.push(t("tools.parameterNameCannotBeEmpty"))
        }
        if (showErrors(errors)) return

        const fromData = fromDataRef.current
        const editOneFunction = delShow && selectedEditFunctionName && !isAdvancedOnly
        const saveAsExistingTool = !delShow && selectedExistingTool && !isAdvancedOnly
        const mergedOpenApiSchema = saveAsExistingTool
            ? mergeOpenApiSchemas(
                selectedExistingTool.openapi_schema,
                formState.schemaContent,
                formState.toolName,
                formState.description || selectedExistingTool.description
            )
            : editOneFunction
                ? replaceOpenApiOperation(
                    originalToolRef.current.openapi_schema,
                    formState.schemaContent,
                    selectedEditFunctionName,
                    formState.toolName,
                    formState.description || originalToolRef.current.description
                )
            : formState.schemaContent
        const mergedChildren = saveAsExistingTool
            ? [...(selectedExistingTool.children || []), ...(fromData.children || [])]
            : editOneFunction
                ? [
                    ...(originalToolRef.current.children || []).filter((child) => child.name !== selectedEditFunctionName),
                    ...(fromData.children || [])
                ]
            : fromData.children
        const data = {
            ...fromData,
            ...(saveAsExistingTool ? selectedExistingTool : {}),
            ...(editOneFunction ? originalToolRef.current : {}),
            api_key: formState.apiKey || fromData.api_key,
            auth_method: formState.authMethod === "apikey" ? 1 : 0,
            auth_type: formState.authType,
            name: formState.toolName,
            description: formState.description || fromData.description,
            openapi_schema: mergedOpenApiSchema,
            children: mergedChildren,
            api_location: formState.apiLocation,
            parameter_name: formState.parameter
        }

        const methodApi = (delShow || saveAsExistingTool) ? updateTool : createTool
        captureAndAlertRequestErrorHoc(methodApi(data)).then(res => {
            if (!res) return
            setEditShow(false)
            props.onReload()
            message({ description: t("skills.saveSuccessful"), variant: "success" })
        })
    }

    const handleDelete = () => {
        bsConfirm({
            title: t("prompt"),
            desc: t("skills.deleteSure"),
            onOk(next) {
                captureAndAlertRequestErrorHoc(deleteTool(fromDataRef.current.id)).then(res => {
                    if (res === false) return
                    props.onReload()
                    setEditShow(false)
                    next()
                })
            }
        })
    }

    const stepDisabled = useMemo(() => ({
        prev: step === 1,
        next: step === 3
    }), [step])

    return <div>
        <Dialog open={functionSelectShow} onOpenChange={(open) => {
            setFunctionSelectShow(open)
            if (!open) setFunctionSelectTool(null)
        }}>
            <DialogContent className="sm:max-w-[620px]">
                <DialogHeader>
                    <DialogTitle>选择要编辑的功能</DialogTitle>
                </DialogHeader>
                <div className="max-h-[520px] overflow-y-auto py-2">
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead>功能</TableHead>
                                <TableHead>描述</TableHead>
                                <TableHead>方法</TableHead>
                                <TableHead>路径</TableHead>
                                <TableHead className="w-[88px]">操作</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {(functionSelectTool?.children || []).map((item) => {
                                const extra = parseExtra(item.extra)
                                return <TableRow key={item.id || item.name}>
                                    <TableCell>{item.name}</TableCell>
                                    <TableCell>{item.desc}</TableCell>
                                    <TableCell>{extra.method?.toUpperCase?.() || "-"}</TableCell>
                                    <TableCell>{extra.path || "-"}</TableCell>
                                    <TableCell>
                                        <Button size="sm" variant="outline" onClick={() => startEdit(functionSelectTool, item.name)}>
                                            编辑
                                        </Button>
                                    </TableCell>
                                </TableRow>
                            })}
                        </TableBody>
                    </Table>
                </div>
            </DialogContent>
        </Dialog>
        <Sheet open={editShow} onOpenChange={setEditShow}>
            <SheetContent className="w-[920px] sm:max-w-[920px] p-0 bg-background-login">
                <SheetHeader className="px-6 py-4 border-b">
                    <SheetTitle>{delShow ? t("edit") : t("create")}{t("tools.createCustomTool")}</SheetTitle>
                </SheetHeader>

                <div className="h-[calc(100vh-132px)] overflow-y-auto px-8 pb-8 scrollbar-hide">
                    <StepHeader current={step} />
                    {step === 1 && <BaseInfoStep
                        formState={formState}
                        updateForm={updateForm}
                        existingTools={existingApiTools}
                        onSelectToolName={handleSelectToolName}
                        disabledSelectExisting={delShow}
                    />}
                    {step === 2 && <ParamsStep
                        requestParams={requestParams}
                        responseParams={responseParams}
                        addParam={addParam}
                        updateParam={updateParam}
                        deleteParam={deleteParam}
                    />}
                    {step === 3 && <PreviewStep
                        tableData={tableData}
                        previewing={previewing}
                        testStatus={testStatus}
                        onPreview={handlePreview}
                        onTest={(item) => testDialogRef.current.open(item, fromDataRef.current, formState, (success) => {
                            setTestStatus(success ? "success" : "failed")
                        })}
                    />}

                    <AdvancedOpenApi
                        open={advancedOpen}
                        setOpen={setAdvancedOpen}
                        schemaUrl={schemaUrl}
                        formState={formState}
                        updateForm={updateForm}
                        handleImportSchema={handleImportSchema}
                        handleSelectTemplate={handleSelectTemplate}
                        handleParseSchema={handleParseSchema}
                    />
                </div>

                <SheetFooter className="absolute bottom-0 right-0 w-full px-6 py-4 bg-background-login border-t">
                    {delShow && (user.role === "admin" || isSelf || isWrite) && (
                        <Button size="sm" variant="destructive" className="absolute left-6" onClick={handleDelete}>
                            {t("tools.delete")}
                        </Button>
                    )}
                    <Button size="sm" variant="outline" disabled={stepDisabled.prev} onClick={() => setStep(prev => prev - 1)}>
                        上一步
                    </Button>
                    {step < 3 && <Button size="sm" className="text-[white]" disabled={previewing} onClick={handleNext}>
                        下一步
                    </Button>}
                    {step === 3 && <Button size="sm" className="text-[white]" disabled={previewing} onClick={handleSave}>
                        {t("tools.save")}
                    </Button>}
                    <Button size="sm" variant="outline" onClick={() => setEditShow(false)}>{t("tools.cancel")}</Button>
                </SheetFooter>
            </SheetContent>
        </Sheet>
        <TestDialog ref={testDialogRef} />
    </div>
})

export default EditTool

const StepHeader = ({ current }) => (
    <div className="flex items-center justify-center gap-4 py-6">
        {steps.map((label, index) => {
            const stepNo = index + 1
            const active = current >= stepNo
            return <div className="flex items-center gap-3" key={label}>
                <div className={`size-7 rounded-full flex items-center justify-center text-sm ${active ? "bg-primary text-white" : "bg-gray-200 text-gray-500"}`}>
                    {stepNo}
                </div>
                <span className={active ? "text-primary font-medium" : "text-muted-foreground"}>{label}</span>
                {index < steps.length - 1 && <div className={`w-14 h-px ${current > stepNo ? "bg-primary" : "bg-gray-200"}`} />}
            </div>
        })}
    </div>
)

const BaseInfoStep = ({ formState, updateForm, existingTools = [], onSelectToolName, disabledSelectExisting }) => (
    <div className="space-y-6">
        <div className="grid grid-cols-2 gap-5">
            <Field label="工具类型" required hint="工具的分组类别名称（支持中文），相同类型的接口将被合并为一个工具展示">
                <Input
                    value={formState.toolName}
                    list={disabledSelectExisting ? undefined : "api-tool-name-options"}
                    placeholder="例如：天气助手"
                    onChange={(e) => onSelectToolName?.(e.target.value)}
                />
                {!disabledSelectExisting && <datalist id="api-tool-name-options">
                    {existingTools.map((tool) => <option key={tool.id} value={tool.name} />)}
                </datalist>}
                {!disabledSelectExisting && formState.selectedToolTypeId && (
                    <p className="mt-1 text-xs text-muted-foreground">将作为新的功能追加到已有工具类型下</p>
                )}
            </Field>
            <Field label="功能" required hint="大模型识别调用的功能唯一标识，必须以英文、数字或下划线命名">
                <Input value={formState.toolCode} placeholder="例如：get_current_weather" onChange={(e) => updateForm({ toolCode: e.target.value })} />
            </Field>
            <Field label="HTTP 方法" required hint="请求该 API 的 HTTP 方法类型">
                <Select value={formState.method} onValueChange={(value: HttpMethod) => updateForm({ method: value })}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                        <SelectGroup>
                            {["get", "post", "put", "delete"].map(method => <SelectItem key={method} value={method}>{method.toUpperCase()}</SelectItem>)}
                        </SelectGroup>
                    </SelectContent>
                </Select>
            </Field>
            <Field label="请求 host" required hint="外部 API 的基础服务地址，必须以 http:// 或 https:// 开头">
                <Input value={formState.serverHost} placeholder="例如：https://api.weather.com" onChange={(e) => updateForm({ serverHost: e.target.value })} />
            </Field>
            <Field label="请求路径" required hint="以 / 开头的具体接口路由，支持通过 {参数名} 动态声明路径参数">
                <Input value={formState.path} placeholder="例如：/v1/weather 或 /v1/users/{userId}" onChange={(e) => updateForm({ path: e.target.value })} />
            </Field>
            <Field label="鉴权方式" hint="访问该外部接口时所需要的安全认证机制">
                <RadioGroup value={formState.authMethod} className="flex h-9 items-center gap-5" onValueChange={(value: "none" | "apikey") => updateForm({ authMethod: value })}>
                    <div className="flex items-center space-x-2"><RadioGroupItem value="none" id="auth-none" /><Label htmlFor="auth-none">无</Label></div>
                    <div className="flex items-center space-x-2"><RadioGroupItem value="apikey" id="auth-key" /><Label htmlFor="auth-key">API Key</Label></div>
                </RadioGroup>
            </Field>
        </div>

        {formState.authMethod === "apikey" && <div className="grid grid-cols-2 gap-5 rounded-md border bg-background-main p-4">
            <Field label="认证类型" hint="API 凭证在请求中的具体发送格式">
                <RadioGroup value={formState.authType} className="flex h-9 items-center gap-5" onValueChange={(value) => updateForm({ authType: value })}>
                    <div className="flex items-center space-x-2"><RadioGroupItem value="basic" id="auth-basic" /><Label htmlFor="auth-basic">Basic</Label></div>
                    <div className="flex items-center space-x-2"><RadioGroupItem value="bearer" id="auth-bearer" /><Label htmlFor="auth-bearer">Bearer</Label></div>
                    <div className="flex items-center space-x-2"><RadioGroupItem value="custom" id="auth-custom" /><Label htmlFor="auth-custom">Custom</Label></div>
                </RadioGroup>
            </Field>
            <Field label="API Key" required hint="访问该 API 的认证 Token 凭证值">
                <Input value={formState.apiKey} placeholder="请输入 API Key" onChange={(e) => updateForm({ apiKey: e.target.value })} />
            </Field>
            {formState.authType === "custom" && <>
                <Field label="API Key 位置" hint="认证字段应该放置在请求的 Header 还是 Query 参数中">
                    <RadioGroup value={formState.apiLocation} className="flex h-9 items-center gap-5" onValueChange={(value: "query" | "header") => updateForm({ apiLocation: value })}>
                        <div className="flex items-center space-x-2"><RadioGroupItem value="query" id="auth-query" /><Label htmlFor="auth-query">Query</Label></div>
                        <div className="flex items-center space-x-2"><RadioGroupItem value="header" id="auth-header" /><Label htmlFor="auth-header">Header</Label></div>
                    </RadioGroup>
                </Field>
                <Field label="参数名" required hint="接收 API Key 的自定义参数字段名称">
                    <Input value={formState.parameter} placeholder="例如：X-API-KEY 或 Authorization" onChange={(e) => updateForm({ parameter: e.target.value })} />
                </Field>
            </>}
        </div>}

        <Field label="工具描述" hint="详细描述该工具的作用、调用时机以及返回结果，供大模型分析决策调用时使用">
            <Textarea value={formState.description} className="min-h-28" placeholder="说明这个工具什么时候使用、输入什么、返回什么。例如：此接口用于查询指定城市的实时天气数据，输入参数为 city，返回当前的温度和天气状况描述。" onChange={(e) => updateForm({ description: e.target.value })} />
        </Field>
    </div>
)

const ParamsStep = ({ requestParams, responseParams, addParam, updateParam, deleteParam }) => (
    <div className="space-y-8">
        <ParamTable
            title="插件工具入参定义"
            rows={requestParams}
            kind="request"
            emptyText="暂无入参字段"
            onAdd={() => addParam("request")}
            onChange={updateParam}
            onDelete={deleteParam}
        />
        <ParamTable
            title="插件工具出参定义"
            rows={responseParams}
            kind="response"
            emptyText="暂无出参字段，出参仅用于说明展示"
            onAdd={() => addParam("response")}
            onChange={updateParam}
            onDelete={deleteParam}
        />
    </div>
)

const ParamTable = ({ title, rows, kind, emptyText, onAdd, onChange, onDelete }) => (
    <div>
        <div className="mb-3 flex items-center justify-between">
            <h3 className="font-medium">{title}</h3>
            <Button size="sm" variant="outline" onClick={onAdd}><Plus className="size-4" /> 添加字段</Button>
        </div>
        <Table>
            <TableHeader>
                <TableRow>
                    <TableHead>字段名称</TableHead>
                    <TableHead>字段</TableHead>
                    {kind === "request" && <TableHead>位置</TableHead>}
                    <TableHead>类型</TableHead>
                    {kind === "request" && <TableHead>是否必填</TableHead>}
                    <TableHead>描述</TableHead>
                    <TableHead className="w-[72px]">操作</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {rows.map(row => <TableRow key={row.id}>
                    <TableCell><Input value={row.label} placeholder="例如：城市名称" onChange={(e) => onChange(kind, row.id, { label: e.target.value })} /></TableCell>
                    <TableCell><Input value={row.name} placeholder="例如：city" onChange={(e) => onChange(kind, row.id, { name: e.target.value })} /></TableCell>
                    {kind === "request" && <TableCell>
                        <Select value={row.in} onValueChange={(value: ParamIn) => onChange(kind, row.id, { in: value })}>
                            <SelectTrigger className="w-[100px]"><SelectValue /></SelectTrigger>
                            <SelectContent>{paramLocations.map(item => <SelectItem key={item} value={item}>{item}</SelectItem>)}</SelectContent>
                        </Select>
                    </TableCell>}
                    <TableCell>
                        <Select value={row.type} onValueChange={(value: FieldType) => onChange(kind, row.id, { type: value })}>
                            <SelectTrigger className="w-[110px]"><SelectValue /></SelectTrigger>
                            <SelectContent>{fieldTypes.map(item => <SelectItem key={item} value={item}>{item}</SelectItem>)}</SelectContent>
                        </Select>
                    </TableCell>
                    {kind === "request" && <TableCell>
                        <Switch checked={row.required} disabled={row.in === "path"} onCheckedChange={(checked) => onChange(kind, row.id, { required: checked })} />
                    </TableCell>}
                    <TableCell><Input value={row.description} placeholder="例如：要查询的城市，如北京" onChange={(e) => onChange(kind, row.id, { description: e.target.value })} /></TableCell>
                    <TableCell>
                        <Button size="icon" variant="ghost" onClick={() => onDelete(kind, row.id)}><Trash2 className="size-4" /></Button>
                    </TableCell>
                </TableRow>)}
                {rows.length === 0 && <TableRow><TableCell colSpan={kind === "request" ? 7 : 5} className="h-28 text-center text-muted-foreground">{emptyText}</TableCell></TableRow>}
            </TableBody>
        </Table>
    </div>
)

const PreviewStep = ({ tableData, previewing, testStatus, onPreview, onTest }) => (
    <div className="space-y-6">
        <div className="flex items-center justify-between rounded-md border bg-background-main p-4">
            <div>
                <p className="font-medium">保存前预览</p>
                <p className="mt-1 text-sm text-muted-foreground">测试不是必填项，但建议保存前至少运行一次。</p>
            </div>
            <div className="flex items-center gap-3">
                <span className={`text-sm ${testStatus === "success" ? "text-green-600" : testStatus === "failed" ? "text-red-600" : "text-muted-foreground"}`}>
                    {testStatus === "success" ? "测试成功" : testStatus === "failed" ? "测试失败" : "未测试"}
                </span>
                <Button variant="outline" disabled={previewing} onClick={onPreview}>重新生成预览</Button>
            </div>
        </div>
        <Table>
            <TableHeader>
                <TableRow>
                    <TableHead>名称</TableHead>
                    <TableHead>描述</TableHead>
                    <TableHead>方法</TableHead>
                    <TableHead>路径</TableHead>
                    <TableHead>操作</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {tableData.length ? tableData.map((item, index) =>
                    <TableRow key={index}>
                        <TableCell>{item.name}</TableCell>
                        <TableCell>{item.desc}</TableCell>
                        <TableCell>{item.extra?.method}</TableCell>
                        <TableCell>{item.extra?.path}</TableCell>
                        <TableCell><Button size="sm" variant="outline" onClick={() => onTest(item)}>测试</Button></TableCell>
                    </TableRow>
                ) : <TableRow><TableCell colSpan={5} className="h-28 text-center text-muted-foreground">请先生成预览</TableCell></TableRow>}
            </TableBody>
        </Table>
    </div>
)

const AdvancedOpenApi = ({ open, setOpen, schemaUrl, formState, updateForm, handleImportSchema, handleSelectTemplate, handleParseSchema }) => (
    <div className="mt-8 rounded-md border bg-background-main">
        <button className="flex w-full items-center justify-between px-4 py-3 text-left" onClick={() => setOpen(!open)}>
            <span className="font-medium">高级 OpenAPI 配置</span>
            {open ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
        </button>
        {open && <div className="space-y-4 border-t p-4">
            <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                    <Switch checked={formState.advancedMode} onCheckedChange={(checked) => updateForm({ advancedMode: checked })} />
                    <span className="text-sm">使用高级 OpenAPI 模式保存</span>
                    <QuestionTooltip content="导入多接口 OpenAPI 时建议开启，避免字段映射丢失。" />
                </div>
                <div className="flex gap-2">
                    <Popover>
                        <PopoverTrigger asChild>
                            <Button variant="outline"><Plus className="size-4" /> 从 URL 导入</Button>
                        </PopoverTrigger>
                        <PopoverContent className="w-80" align="end">
                            <div className="flex items-center gap-4">
                                <Input placeholder="https://api.example.com/openapi.json" onChange={(e) => schemaUrl.current = e.target.value} />
                                <PopoverClose>
                                    <Button size="sm" className="w-16" onClick={handleImportSchema}>导入</Button>
                                </PopoverClose>
                            </div>
                        </PopoverContent>
                    </Popover>
                    <Select value="1" onValueChange={(k) => handleSelectTemplate(k)}>
                        <SelectTrigger className="w-[120px]"><span>示例</span></SelectTrigger>
                        <SelectContent>
                            <SelectGroup>
                                <SelectItem value="json">天气(JSON)</SelectItem>
                                <SelectItem value="yaml">宠物商店(YAML)</SelectItem>
                            </SelectGroup>
                        </SelectContent>
                    </Select>
                    <Button variant="outline" onClick={() => handleParseSchema(formState.schemaContent)}>解析</Button>
                </div>
            </div>
            <Textarea
                className="min-h-64 font-mono"
                value={formState.schemaContent}
                placeholder={`支持 JSON 或 YAML 格式的 OpenAPI 规范定义，例如：
{
  "openapi": "3.1.0",
  "info": {
    "title": "Weather API",
    "version": "1.0.0"
  },
  "paths": {
    "/weather": {
      "get": {
        "operationId": "get_weather",
        "description": "查询城市天气"
      }
    }
  }
}`}
                onChange={(e) => updateForm({ schemaContent: e.target.value, advancedMode: true })}
            />
        </div>}
    </div>
)

const Field = ({ label, required = false, hint, children }) => (
    <div>
        <Label className="mb-2 block">{required && <span className="text-red-500">*</span>} {label}</Label>
        {children}
        {hint && <p className="mt-1.5 text-xs text-muted-foreground">{hint}</p>}
    </div>
)

const useApiTableData = () => {
    const [tableData, setTableData] = useState([])

    const setData = (objs = []) => {
        const newObjs = objs.map(obj => ({
            ...obj,
            extra: typeof obj.extra === "string" ? JSON.parse(obj.extra) : obj.extra
        }))
        setTableData(newObjs)
    }

    return [tableData, setData] as const
}

const parseExtra = (extra) => {
    try {
        return extra ? (typeof extra === "string" ? JSON.parse(extra) : extra) : {}
    } catch {
        return {}
    }
}

const mergeOpenApiSchemas = (baseSchema: string, nextSchema: string, title: string, description: string) => {
    try {
        const base = JSON.parse(baseSchema || "{}")
        const next = JSON.parse(nextSchema || "{}")
        const merged = {
            ...base,
            openapi: base.openapi || next.openapi || "3.1.0",
            info: {
                ...(base.info || {}),
                title,
                description,
                version: base.info?.version || next.info?.version || "v1.0.0"
            },
            servers: base.servers?.length ? base.servers : next.servers,
            paths: { ...(base.paths || {}) },
            components: {
                ...(base.components || {}),
                schemas: {
                    ...(base.components?.schemas || {}),
                    ...(next.components?.schemas || {})
                },
                securitySchemes: {
                    ...(base.components?.securitySchemes || {}),
                    ...(next.components?.securitySchemes || {})
                }
            }
        }

        Object.entries(next.paths || {}).forEach(([path, methods]: [string, any]) => {
            merged.paths[path] = {
                ...(merged.paths[path] || {}),
                ...methods
            }
        })

        return JSON.stringify(merged, null, 2)
    } catch {
        return nextSchema
    }
}

const replaceOpenApiOperation = (baseSchema: string, nextSchema: string, oldOperationId: string, title: string, description: string) => {
    try {
        const base = JSON.parse(baseSchema || "{}")
        const next = JSON.parse(nextSchema || "{}")
        const nextPath = Object.keys(next.paths || {})[0]
        const nextMethod = nextPath ? Object.keys(next.paths[nextPath] || {})[0] : ""
        if (!nextPath || !nextMethod) return nextSchema

        Object.entries(base.paths || {}).forEach(([path, methods]: [string, any]) => {
            Object.keys(methods || {}).forEach((method) => {
                if (methods[method]?.operationId === oldOperationId) {
                    delete methods[method]
                    if (Object.keys(methods).length === 0) delete base.paths[path]
                }
            })
        })

        base.info = {
            ...(base.info || {}),
            title,
            description,
            version: base.info?.version || next.info?.version || "v1.0.0"
        }
        base.paths = base.paths || {}
        base.paths[nextPath] = {
            ...(base.paths[nextPath] || {}),
            [nextMethod]: next.paths[nextPath][nextMethod]
        }
        base.components = {
            ...(base.components || {}),
            schemas: {
                ...(base.components?.schemas || {}),
                ...(next.components?.schemas || {})
            },
            securitySchemes: {
                ...(base.components?.securitySchemes || {}),
                ...(next.components?.securitySchemes || {})
            }
        }

        return JSON.stringify(base, null, 2)
    } catch {
        return nextSchema
    }
}

const extractSingleOperationSchema = (tool, child) => {
    try {
        const schema = JSON.parse(tool.openapi_schema || "{}")
        const extra = parseExtra(child?.extra)
        const methodInfo = schema.paths?.[extra.path]?.[extra.method]
        if (!methodInfo) return tool.openapi_schema || emptySchema
        return JSON.stringify({
            openapi: schema.openapi || "3.1.0",
            info: schema.info || {
                title: tool.name || "",
                description: tool.description || "",
                version: "v1.0.0"
            },
            servers: [{ url: extra.server_host || tool.server_host || "" }],
            paths: {
                [extra.path]: {
                    [extra.method]: methodInfo
                }
            },
            components: schema.components || { schemas: {} }
        }, null, 2)
    } catch {
        return tool.openapi_schema || emptySchema
    }
}

const parseToolToForm = (tool, functionName = "") => {
    const children = tool.children || []
    const first = functionName ? children.find((child) => child.name === functionName) || children[0] : children[0]
    const extra: any = parseExtra(first?.extra)

    const requestParams: ApiParam[] = (first?.api_params || []).map((param, index) => ({
        id: `${Date.now()}_${index}`,
        label: param.description || param.name,
        name: param.name,
        in: param.in || "query",
        type: param.schema?.type || "string",
        required: !!param.required,
        description: param.description || ""
    }))

    const responseParams: ApiParam[] = []
    try {
        const schema = JSON.parse(tool.openapi_schema || "{}")
        const methodInfo = schema.paths?.[extra.path]?.[extra.method]
        const properties = methodInfo?.responses?.["200"]?.content?.["application/json"]?.schema?.properties || {}
        Object.keys(properties).forEach((name, index) => {
            responseParams.push({
                id: `response_${Date.now()}_${index}`,
                label: properties[name].description || name,
                name,
                in: "body",
                type: properties[name].type || "string",
                required: false,
                description: properties[name].description || ""
            })
        })
    } catch {
        // Ignore malformed legacy schemas and keep advanced editing available.
    }

    const isSingleApi = children.length === 1 || !!functionName
    const schemaContent = functionName ? extractSingleOperationSchema(tool, first) : (tool.openapi_schema || emptySchema)
    return {
        formState: {
            ...formData,
            toolName: tool.name || "",
            toolCode: isSingleApi ? (first?.name || "") : "",
            method: (extra.method || "get") as HttpMethod,
            serverHost: extra.server_host || tool.server_host || "",
            path: extra.path || "",
            description: tool.description || first?.desc || "",
            authType: tool.auth_type || "basic",
            apiKey: tool.api_key || "",
            authMethod: tool.auth_method === 1 ? "apikey" : "none",
            apiLocation: tool.api_location || "query",
            parameter: tool.parameter_name || "",
            schemaContent,
            advancedMode: !isSingleApi
        },
        requestParams,
        responseParams,
        previewChildren: first ? [first] : []
    }
}

const Example = {
    json: `{
  "openapi": "3.1.0",
  "info": {
    "title": "Get weather data",
    "description": "Retrieves current weather data for a location.",
    "version": "v1.0.0"
  },
  "servers": [
    {
      "url": "https://weather.example.com"
    }
  ],
  "paths": {
    "/location": {
      "get": {
        "summary": "Get weather",
        "description": "Get temperature for a specific location",
        "operationId": "GetCurrentWeather",
        "parameters": [
          {
            "name": "location",
            "in": "query",
            "description": "The city and state to retrieve the weather for",
            "required": true,
            "schema": {
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "description": "Successful response"
          }
        }
      }
    }
  },
  "components": {
    "schemas": {}
  }
}`,
    yaml: `openapi: "3.0.0"
info:
  version: 1.0.0
  title: Swagger Petstore
servers:
  - url: https://petstore.swagger.io/v1
paths:
  /pets:
    get:
      summary: List all pets
      operationId: listPets
      parameters:
        - name: limit
          in: query
          description: How many items to return at one time
          required: false
          schema:
            type: integer
      responses:
        '200':
          description: A paged array of pets
    post:
      summary: Create a pet
      operationId: createPets
      responses:
        '201':
          description: Null response
components:
  schemas: {}`
}
