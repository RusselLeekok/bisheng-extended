import React, { useState, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/bs-ui/button";
import { Input } from "@/components/bs-ui/input";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/bs-ui/select";
import { Switch } from "@/components/bs-ui/switch";
import { Slider } from "@/components/bs-ui/slider";
import { Dialog, DialogContent, DialogTrigger, DialogHeader, DialogTitle, DialogFooter } from "@/components/bs-ui/dialog";
import { Label } from "@/components/bs-ui/label";
import { Trash2, Plus, Info, Globe, ShieldAlert, Settings, FileCode } from "lucide-react";
import VarInput from "./VarInput";

// 简易的 cURL 解析器，用于解析并自动填入面板
function parseCurl(curlString: string) {
    const cleanCurl = curlString.trim().replace(/\\\n/g, ' ');
    const args: string[] = [];
    let current = '';
    let inQuote = false;
    let quoteChar = '';
    
    for (let i = 0; i < cleanCurl.length; i++) {
        const char = cleanCurl[i];
        if (char === '"' || char === "'") {
            if (inQuote && char === quoteChar) {
                inQuote = false;
            } else if (!inQuote) {
                inQuote = true;
                quoteChar = char;
            } else {
                current += char;
            }
        } else if (char === ' ' && !inQuote) {
            if (current) {
                args.push(current);
                current = '';
            }
        } else {
            current += char;
        }
    }
    if (current) {
        args.push(current);
    }

    if (args[0] !== 'curl') {
        const curlIdx = args.indexOf('curl');
        if (curlIdx !== -1) {
            args.splice(0, curlIdx);
        }
    }

    let method = 'GET';
    let url = '';
    const headers: { key: string; value: string; type: string }[] = [];
    let body = '';
    let bodyType = 'none';
    let sslVerify = true;

    for (let i = 1; i < args.length; i++) {
        const arg = args[i];
        if (arg === '-X' || arg === '--request') {
            method = args[++i]?.toUpperCase() || 'GET';
        } else if (arg === '-H' || arg === '--header') {
            const headerStr = args[++i] || '';
            const idx = headerStr.indexOf(':');
            if (idx !== -1) {
                const key = headerStr.slice(0, idx).trim();
                const val = headerStr.slice(idx + 1).trim();
                headers.push({ key, value: val, type: "input" });
            }
        } else if (['-d', '--data', '--data-raw', '--data-binary', '--data-urlencode'].includes(arg)) {
            body = args[++i] || '';
            bodyType = 'raw';
            if (method === 'GET') method = 'POST';
        } else if (arg === '-k' || arg === '--insecure') {
            sslVerify = false;
        } else if (arg.startsWith('http://') || arg.startsWith('https://')) {
            url = arg;
        } else if (arg === '--url') {
            url = args[++i] || '';
        }
    }

    const hasJsonHeader = headers.some(
        (h) => h.key.toLowerCase() === 'content-type' && h.value.toLowerCase().includes('application/json')
    );
    if (hasJsonHeader && body) {
        bodyType = 'JSON';
    }

    return { method, url, headers, body, bodyType, sslVerify };
}

export default function HttpConfigItem({ nodeId, data, onChange, onValidate, onVarEvent, i18nPrefix }) {
    const { t } = useTranslation('flow');

    // 初始化配置数据
    const [config, setConfig] = useState(() => {
        const defaultVal = {
            method: "POST",
            url: "",
            headers: [],
            params: [],
            body_type: "JSON",
            body_json: "",
            body_form_data: [],
            body_urlencoded: [],
            body_raw: "",
            body_binary: "",
            ssl_verify: true,
            timeout: 60,
            retry_on_failure: true,
            max_retries: 3,
            retry_interval: 100,
            error_handling: "none",
            auth: {
                type: "none",
                api_key: "",
                api_location: "header",
                parameter_name: ""
            }
        };
        return { ...defaultVal, ...data.value };
    });

    const [activeTab, setActiveTab] = useState<"headers" | "params" | "body">("headers");
    const [curlInput, setCurlInput] = useState("");
    const [isCurlOpen, setIsCurlOpen] = useState(false);
    const [isAuthOpen, setIsAuthOpen] = useState(false);

    // 鉴权配置状态映射
    const [authConfig, setAuthConfig] = useState(config.auth || {
        type: "none",
        api_key: "",
        api_location: "header",
        parameter_name: ""
    });

    // 触发外部修改
    const handleUpdate = (updatedConfig) => {
        setConfig(updatedConfig);
        onChange(updatedConfig);
    };

    const handleConfigChange = (key: string, val: any) => {
        const updated = { ...config, [key]: val };
        handleUpdate(updated);
    };

    // --- Headers 管理 ---
    const addHeader = () => {
        const updated = {
            ...config,
            headers: [...config.headers, { key: "", value: "", type: "input" }]
        };
        handleUpdate(updated);
    };

    const deleteHeader = (index: number) => {
        const updated = {
            ...config,
            headers: config.headers.filter((_, i) => i !== index)
        };
        handleUpdate(updated);
    };

    const updateHeader = (index: number, field: "key" | "value", val: string) => {
        const updatedHeaders = config.headers.map((h, i) => {
            if (i === index) {
                return { ...h, [field]: val };
            }
            return h;
        });
        handleUpdate({ ...config, headers: updatedHeaders });
    };

    // --- Params 管理 ---
    const addParam = () => {
        const updated = {
            ...config,
            params: [...config.params, { key: "", value: "", type: "input" }]
        };
        handleUpdate(updated);
    };

    const deleteParam = (index: number) => {
        const updated = {
            ...config,
            params: config.params.filter((_, i) => i !== index)
        };
        handleUpdate(updated);
    };

    const updateParam = (index: number, field: "key" | "value", val: string) => {
        const updatedParams = config.params.map((p, i) => {
            if (i === index) {
                return { ...p, [field]: val };
            }
            return p;
        });
        handleUpdate({ ...config, params: updatedParams });
    };

    // --- Body 表单管理 (FormData / UrlEncoded) ---
    const addBodyParam = (type: "body_form_data" | "body_urlencoded") => {
        const updated = {
            ...config,
            [type]: [...(config[type] || []), { key: "", value: "", type: "input" }]
        };
        handleUpdate(updated);
    };

    const deleteBodyParam = (type: "body_form_data" | "body_urlencoded", index: number) => {
        const updated = {
            ...config,
            [type]: (config[type] || []).filter((_, i) => i !== index)
        };
        handleUpdate(updated);
    };

    const updateBodyParam = (type: "body_form_data" | "body_urlencoded", index: number, field: "key" | "value", val: string) => {
        const updatedParams = (config[type] || []).map((p, i) => {
            if (i === index) {
                return { ...p, [field]: val };
            }
            return p;
        });
        handleUpdate({ ...config, [type]: updatedParams });
    };

    // --- cURL 解析导入 ---
    const handleCurlImport = () => {
        if (!curlInput.trim()) return;
        try {
            const parsed = parseCurl(curlInput);
            const updated = {
                ...config,
                method: parsed.method,
                url: parsed.url,
                headers: parsed.headers,
                body_type: parsed.bodyType,
                ssl_verify: parsed.sslVerify,
                body_json: parsed.bodyType === "JSON" ? parsed.body : config.body_json,
                body_raw: parsed.bodyType === "raw" ? parsed.body : config.body_raw,
            };
            handleUpdate(updated);
            setIsCurlOpen(false);
            setCurlInput("");
        } catch (e) {
            console.error("Parse cURL failed", e);
        }
    };

    // --- 鉴权应用 ---
    const handleAuthApply = () => {
        handleUpdate({ ...config, auth: authConfig });
        setIsAuthOpen(false);
    };

    // 方法标签颜色映射
    const methodColors = {
        GET: "text-emerald-500 bg-emerald-50 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-900",
        POST: "text-amber-500 bg-amber-50 dark:bg-amber-950/30 border-amber-200 dark:border-amber-900",
        PUT: "text-blue-500 bg-blue-50 dark:bg-blue-950/30 border-blue-200 dark:border-blue-900",
        DELETE: "text-rose-500 bg-rose-50 dark:bg-rose-950/30 border-rose-200 dark:border-rose-900"
    };

    return (
        <div className="flex flex-col gap-4 text-sm w-full dark:text-gray-200">
            {/* 1. API 设置行：方法、URL、鉴权与导入 cURL */}
            <div className="flex flex-col gap-2">
                <div className="flex justify-between items-center text-xs text-muted-foreground">
                    <span className="font-semibold flex items-center gap-1">
                        <Globe size={14} className="text-primary" /> API 设置
                    </span>
                    <div className="flex gap-2">
                        {/* 导入 cURL 弹框 */}
                        <Dialog open={isCurlOpen} onOpenChange={setIsCurlOpen}>
                            <DialogTrigger asChild>
                                <Button size="sm" variant="outline" className="h-7 text-xs border-dashed gap-1">
                                    <FileCode size={12} /> 导入 cURL
                                </Button>
                            </DialogTrigger>
                            <DialogContent className="sm:max-w-[500px]">
                                <DialogHeader>
                                    <DialogTitle>导入 cURL 命令行</DialogTitle>
                                </DialogHeader>
                                <div className="py-2">
                                    <textarea
                                        value={curlInput}
                                        onChange={(e) => setCurlInput(e.target.value)}
                                        placeholder="在此处粘贴 curl 'https://api.example.com' -H '...' ..."
                                        className="w-full h-32 p-3 text-xs font-mono border rounded-md bg-search-input dark:text-gray-100 focus:outline-none focus:ring-1 focus:ring-primary"
                                    />
                                </div>
                                <DialogFooter>
                                    <Button size="sm" variant="ghost" onClick={() => setIsCurlOpen(false)}>取消</Button>
                                    <Button size="sm" onClick={handleCurlImport}>确定解析并填充</Button>
                                </DialogFooter>
                            </DialogContent>
                        </Dialog>

                        {/* 鉴权设置弹框 */}
                        <Dialog open={isAuthOpen} onOpenChange={setIsAuthOpen}>
                            <DialogTrigger asChild>
                                <Button size="sm" variant="outline" className="h-7 text-xs gap-1">
                                    <Settings size={12} /> 
                                    鉴权: {config.auth?.type === "none" || !config.auth?.type ? "无" : config.auth.type}
                                </Button>
                            </DialogTrigger>
                            <DialogContent className="sm:max-w-[400px]">
                                <DialogHeader>
                                    <DialogTitle>接口鉴权设置</DialogTitle>
                                </DialogHeader>
                                <div className="flex flex-col gap-3 py-2">
                                    <div className="flex flex-col gap-1">
                                        <Label className="text-xs">鉴权类型</Label>
                                        <Select
                                            value={authConfig.type}
                                            onValueChange={(val) => setAuthConfig({ ...authConfig, type: val })}
                                        >
                                            <SelectTrigger className="h-8">
                                                <SelectValue />
                                            </SelectTrigger>
                                            <SelectContent>
                                                <SelectItem value="none">无鉴权</SelectItem>
                                                <SelectItem value="custom">Custom API Key</SelectItem>
                                                <SelectItem value="basic">Basic Auth</SelectItem>
                                                <SelectItem value="bearer">Bearer Token</SelectItem>
                                            </SelectContent>
                                        </Select>
                                    </div>
                                    {authConfig.type !== "none" && (
                                        <>
                                            <div className="flex flex-col gap-1">
                                                <Label className="text-xs">
                                                    {authConfig.type === "basic" ? "密码 / 密钥" : "API Key / Token"}
                                                </Label>
                                                <Input
                                                    type="password"
                                                    value={authConfig.api_key}
                                                    onChange={(e) => setAuthConfig({ ...authConfig, api_key: e.target.value })}
                                                    className="h-8"
                                                    placeholder="请输入密钥值"
                                                />
                                            </div>
                                            {authConfig.type === "custom" && (
                                                <>
                                                    <div className="flex flex-col gap-1">
                                                        <Label className="text-xs">Key 作用域位置</Label>
                                                        <Select
                                                            value={authConfig.api_location}
                                                            onValueChange={(val) => setAuthConfig({ ...authConfig, api_location: val })}
                                                        >
                                                            <SelectTrigger className="h-8">
                                                                <SelectValue />
                                                            </SelectTrigger>
                                                            <SelectContent>
                                                                <SelectItem value="header">Headers (Header 头部)</SelectItem>
                                                                <SelectItem value="query">Params (URL Query 参数)</SelectItem>
                                                            </SelectContent>
                                                        </Select>
                                                    </div>
                                                    <div className="flex flex-col gap-1">
                                                        <Label className="text-xs">Key 参数字段名</Label>
                                                        <Input
                                                            value={authConfig.parameter_name}
                                                            onChange={(e) => setAuthConfig({ ...authConfig, parameter_name: e.target.value })}
                                                            className="h-8"
                                                            placeholder="例如: Authorization"
                                                        />
                                                    </div>
                                                </>
                                            )}
                                        </>
                                    )}
                                </div>
                                <DialogFooter>
                                    <Button size="sm" variant="ghost" onClick={() => setIsAuthOpen(false)}>取消</Button>
                                    <Button size="sm" onClick={handleAuthApply}>保存设置</Button>
                                </DialogFooter>
                            </DialogContent>
                        </Dialog>
                    </div>
                </div>

                {/* 请求 Method 和 URL */}
                <div className="flex gap-2 items-center">
                    <Select
                        value={config.method}
                        onValueChange={(val) => handleConfigChange("method", val)}
                    >
                        <SelectTrigger className={`w-28 h-9 font-semibold text-center border rounded-md shadow-sm ${methodColors[config.method] || ""}`}>
                            <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                            <SelectItem value="GET" className="text-emerald-600 font-semibold">GET</SelectItem>
                            <SelectItem value="POST" className="text-amber-600 font-semibold">POST</SelectItem>
                            <SelectItem value="PUT" className="text-blue-600 font-semibold">PUT</SelectItem>
                            <SelectItem value="DELETE" className="text-rose-600 font-semibold">DELETE</SelectItem>
                        </SelectContent>
                    </Select>
                    <div className="flex-1">
                        <VarInput
                            nodeId={nodeId}
                            itemKey="url"
                            placeholder="输入 URL，输入变量时请键入 '/' 或 '{'"
                            paramItem={data}
                            value={config.url}
                            mini={true}
                            onChange={(val) => handleConfigChange("url", val)}
                        />
                    </div>
                </div>
            </div>

            {/* 2. 选项卡：HEADERS / PARAMS / BODY */}
            <div className="flex flex-col gap-2 mt-2">
                <div className="flex border-b border-gray-200 dark:border-gray-800 gap-1 pb-1">
                    {(["headers", "params", "body"] as const).map((tab) => (
                        <button
                            key={tab}
                            onClick={() => setActiveTab(tab)}
                            className={`px-3 py-1 text-xs font-semibold rounded-md transition-all ${
                                activeTab === tab
                                    ? "bg-primary/10 text-primary border border-primary/20"
                                    : "text-muted-foreground hover:bg-muted/50"
                            }`}
                        >
                            {tab.toUpperCase()}
                            {tab === "headers" && config.headers.length > 0 && ` (${config.headers.length})`}
                            {tab === "params" && config.params.length > 0 && ` (${config.params.length})`}
                        </button>
                    ))}
                </div>

                {/* Tab 内容区 */}
                <div className="min-h-36 max-h-72 overflow-y-auto pr-1">
                    {/* Headers 面板 */}
                    {activeTab === "headers" && (
                        <div className="flex flex-col gap-2">
                            <div className="grid grid-cols-12 gap-2 text-xs font-semibold text-muted-foreground px-1">
                                <div className="col-span-5">键</div>
                                <div className="col-span-6">值</div>
                                <div className="col-span-1"></div>
                            </div>
                            {config.headers.map((item, index) => (
                                <div key={index} className="grid grid-cols-12 gap-2 items-center">
                                    <div className="col-span-5">
                                        <Input
                                            value={item.key}
                                            placeholder="键"
                                            onChange={(e) => updateHeader(index, "key", e.target.value)}
                                            className="h-8"
                                        />
                                    </div>
                                    <div className="col-span-6">
                                        <VarInput
                                            nodeId={nodeId}
                                            itemKey={`headers.${index}.value`}
                                            placeholder="键入 '/' 键快速插入变量"
                                            paramItem={data}
                                            mini={true}
                                            value={item.value}
                                            onChange={(val) => updateHeader(index, "value", val)}
                                        />
                                    </div>
                                    <div className="col-span-1 flex justify-center">
                                        <Button
                                            size="icon"
                                            variant="ghost"
                                            onClick={() => deleteHeader(index)}
                                            className="h-8 w-8 hover:text-red-500"
                                        >
                                            <Trash2 size={14} />
                                        </Button>
                                    </div>
                                </div>
                            ))}
                            <Button
                                size="sm"
                                variant="outline"
                                onClick={addHeader}
                                className="h-8 text-xs border-dashed w-fit mt-1 gap-1"
                            >
                                <Plus size={12} /> 添加 Header
                            </Button>
                        </div>
                    )}

                    {/* Params 面板 */}
                    {activeTab === "params" && (
                        <div className="flex flex-col gap-2">
                            <div className="grid grid-cols-12 gap-2 text-xs font-semibold text-muted-foreground px-1">
                                <div className="col-span-5">键</div>
                                <div className="col-span-6">值</div>
                                <div className="col-span-1"></div>
                            </div>
                            {config.params.map((item, index) => (
                                <div key={index} className="grid grid-cols-12 gap-2 items-center">
                                    <div className="col-span-5">
                                        <Input
                                            value={item.key}
                                            placeholder="键"
                                            onChange={(e) => updateParam(index, "key", e.target.value)}
                                            className="h-8"
                                        />
                                    </div>
                                    <div className="col-span-6">
                                        <VarInput
                                            nodeId={nodeId}
                                            itemKey={`params.${index}.value`}
                                            placeholder="键入 '/' 键快速插入变量"
                                            paramItem={data}
                                            mini={true}
                                            value={item.value}
                                            onChange={(val) => updateParam(index, "value", val)}
                                        />
                                    </div>
                                    <div className="col-span-1 flex justify-center">
                                        <Button
                                            size="icon"
                                            variant="ghost"
                                            onClick={() => deleteParam(index)}
                                            className="h-8 w-8 hover:text-red-500"
                                        >
                                            <Trash2 size={14} />
                                        </Button>
                                    </div>
                                </div>
                            ))}
                            <Button
                                size="sm"
                                variant="outline"
                                onClick={addParam}
                                className="h-8 text-xs border-dashed w-fit mt-1 gap-1"
                            >
                                <Plus size={12} /> 添加 Query 参数
                            </Button>
                        </div>
                    )}

                    {/* Body 面板 */}
                    {activeTab === "body" && (
                        <div className="flex flex-col gap-3">
                            {/* Body 类型单选配置 */}
                            <div className="flex flex-wrap gap-2 p-1 bg-muted/30 rounded-md border border-gray-100 dark:border-gray-800 w-fit">
                                {["none", "form-data", "x-www-form-urlencoded", "JSON", "raw", "binary"].map((bt) => (
                                    <label
                                        key={bt}
                                        className={`flex items-center gap-1.5 px-2 py-0.5 rounded text-xs cursor-pointer select-none border transition-all ${
                                            config.body_type === bt
                                                ? "bg-background text-primary border-primary/20 font-medium shadow-sm"
                                                : "border-transparent text-muted-foreground hover:text-foreground"
                                        }`}
                                    >
                                        <input
                                            type="radio"
                                            name="body_type"
                                            checked={config.body_type === bt}
                                            onChange={() => handleConfigChange("body_type", bt)}
                                            className="hidden"
                                        />
                                        {bt}
                                    </label>
                                ))}
                            </div>

                            {/* Body 具体编辑面板 */}
                            <div className="mt-1">
                                {config.body_type === "none" && (
                                    <div className="flex items-center gap-1.5 text-xs text-muted-foreground py-4 justify-center">
                                        <Info size={14} /> 该请求没有 Body 请求体
                                    </div>
                                )}

                                {config.body_type === "JSON" && (
                                    <div className="flex flex-col gap-1">
                                        <Label className="text-xs text-muted-foreground font-semibold mb-1">
                                            JSON 请求体 <span className="text-red-500">*</span>
                                        </Label>
                                        <VarInput
                                            nodeId={nodeId}
                                            itemKey="body_json"
                                            placeholder="在此编写 JSON 格式参数，支持 '{' 插入变量..."
                                            paramItem={data}
                                            value={config.body_json}
                                            onChange={(val) => handleConfigChange("body_json", val)}
                                        />
                                    </div>
                                )}

                                {config.body_type === "raw" && (
                                    <div className="flex flex-col gap-1">
                                        <Label className="text-xs text-muted-foreground font-semibold mb-1">Raw 请求文本</Label>
                                        <VarInput
                                            nodeId={nodeId}
                                            itemKey="body_raw"
                                            placeholder="在此编写 raw 文本请求体，支持 '{' 插入变量..."
                                            paramItem={data}
                                            value={config.body_raw}
                                            onChange={(val) => handleConfigChange("body_raw", val)}
                                        />
                                    </div>
                                )}

                                {config.body_type === "binary" && (
                                    <div className="flex flex-col gap-1.5">
                                        <Label className="text-xs text-muted-foreground font-semibold">二进制文件路径 / 变量引用</Label>
                                        <VarInput
                                            nodeId={nodeId}
                                            itemKey="body_binary"
                                            placeholder="输入文件引用变量，或二进制文件来源"
                                            paramItem={data}
                                            mini={true}
                                            value={config.body_binary}
                                            onChange={(val) => handleConfigChange("body_binary", val)}
                                        />
                                    </div>
                                )}

                                {(config.body_type === "form-data" || config.body_type === "x-www-form-urlencoded") && (
                                    <div className="flex flex-col gap-2">
                                        <div className="grid grid-cols-12 gap-2 text-xs font-semibold text-muted-foreground px-1">
                                            <div className="col-span-5">键</div>
                                            <div className="col-span-6">值</div>
                                            <div className="col-span-1"></div>
                                        </div>
                                        {(config.body_type === "form-data" ? (config.body_form_data || []) : (config.body_urlencoded || [])).map((item, index) => (
                                            <div key={index} className="grid grid-cols-12 gap-2 items-center">
                                                <div className="col-span-5">
                                                    <Input
                                                        value={item.key}
                                                        placeholder="键"
                                                        onChange={(e) => updateBodyParam(config.body_type === "form-data" ? "body_form_data" : "body_urlencoded", index, "key", e.target.value)}
                                                        className="h-8"
                                                    />
                                                </div>
                                                <div className="col-span-6">
                                                    <VarInput
                                                        nodeId={nodeId}
                                                        itemKey={`${config.body_type}.${index}.value`}
                                                        placeholder="键入 '/' 键快速插入变量"
                                                        paramItem={data}
                                                        mini={true}
                                                        value={item.value}
                                                        onChange={(val) => updateBodyParam(config.body_type === "form-data" ? "body_form_data" : "body_urlencoded", index, "value", val)}
                                                    />
                                                </div>
                                                <div className="col-span-1 flex justify-center">
                                                    <Button
                                                        size="icon"
                                                        variant="ghost"
                                                        onClick={() => deleteBodyParam(config.body_type === "form-data" ? "body_form_data" : "body_urlencoded", index)}
                                                        className="h-8 w-8 hover:text-red-500"
                                                    >
                                                        <Trash2 size={14} />
                                                    </Button>
                                                </div>
                                            </div>
                                        ))}
                                        <Button
                                            size="sm"
                                            variant="outline"
                                            onClick={() => addBodyParam(config.body_type === "form-data" ? "body_form_data" : "body_urlencoded")}
                                            className="h-8 text-xs border-dashed w-fit mt-1 gap-1"
                                        >
                                            <Plus size={12} /> 添加 Parameter
                                        </Button>
                                    </div>
                                )}
                            </div>
                        </div>
                    )}
                </div>
            </div>

            {/* 3. 安全校验与异常控制开关 */}
            <div className="flex flex-col gap-3 border-t border-gray-100 dark:border-gray-800 pt-3 mt-1">
                {/* 验证 SSL 证书 */}
                <div className="flex justify-between items-center h-8">
                    <Label className="text-xs font-semibold flex items-center gap-1">
                        <ShieldAlert size={14} className="text-amber-500" /> 验证 SSL 证书
                    </Label>
                    <Switch
                        checked={config.ssl_verify}
                        onCheckedChange={(bln) => handleConfigChange("ssl_verify", bln)}
                    />
                </div>

                {/* 超时设置 */}
                <div className="flex justify-between items-center h-8">
                    <Label className="text-xs font-semibold">超时设置 (秒)</Label>
                    <Input
                        type="number"
                        min={1}
                        max={600}
                        value={config.timeout}
                        onChange={(e) => handleConfigChange("timeout", parseInt(e.target.value) || 60)}
                        className="w-24 h-8 text-center"
                    />
                </div>

                {/* 失败时重试 */}
                <div className="flex flex-col gap-2">
                    <div className="flex justify-between items-center h-8">
                        <Label className="text-xs font-semibold">失败时重试</Label>
                        <Switch
                            checked={config.retry_on_failure}
                            onCheckedChange={(bln) => handleConfigChange("retry_on_failure", bln)}
                        />
                    </div>

                    {config.retry_on_failure && (
                        <div className="flex flex-col gap-3 p-3 bg-muted/20 border rounded-md mt-1">
                            <div className="flex flex-col gap-1.5">
                                <div className="flex justify-between text-xs text-muted-foreground">
                                    <span>最大重试次数</span>
                                    <span className="font-semibold text-foreground">{config.max_retries} 次</span>
                                </div>
                                <Slider
                                    value={[config.max_retries]}
                                    min={1}
                                    max={10}
                                    step={1}
                                    onValueChange={(v) => handleConfigChange("max_retries", v[0])}
                                />
                            </div>

                            <div className="flex flex-col gap-1.5">
                                <div className="flex justify-between text-xs text-muted-foreground">
                                    <span>重试间隔 (毫秒)</span>
                                    <span className="font-semibold text-foreground">{config.retry_interval} ms</span>
                                </div>
                                <Slider
                                    value={[config.retry_interval]}
                                    min={50}
                                    max={2000}
                                    step={50}
                                    onValueChange={(v) => handleConfigChange("retry_interval", v[0])}
                                />
                            </div>
                        </div>
                    )}
                </div>

                {/* 异常处理 */}
                <div className="flex justify-between items-center h-8">
                    <Label className="text-xs font-semibold">异常处理</Label>
                    <Select
                        value={config.error_handling}
                        onValueChange={(val) => handleConfigChange("error_handling", val)}
                    >
                        <SelectTrigger className="w-40 h-8">
                            <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                            <SelectItem value="none">默认报错中断</SelectItem>
                            <SelectItem value="ignore">静默忽略异常</SelectItem>
                        </SelectContent>
                    </Select>
                </div>
            </div>
        </div>
    );
}
