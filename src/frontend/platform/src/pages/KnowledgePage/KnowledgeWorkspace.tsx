import { FileIcon } from "@/components/bs-icons/file";
import { LoadIcon, LoadingIcon } from "@/components/bs-icons/loading";
import { bsConfirm } from "@/components/bs-ui/alertDialog/useConfirm";
import { Badge } from "@/components/bs-ui/badge";
import { Button } from "@/components/bs-ui/button";
import { Checkbox } from "@/components/bs-ui/checkBox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/bs-ui/dialog";
import {
    DropdownMenu,
    DropdownMenuCheckboxItem,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuLabel,
    DropdownMenuSeparator,
    DropdownMenuTrigger,
} from "@/components/bs-ui/dropdownMenu";
import { Input, SearchInput, Textarea } from "@/components/bs-ui/input";
import AutoPagination from "@/components/bs-ui/pagination/autoPagination";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/bs-ui/table";
import { useToast } from "@/components/bs-ui/toast/use-toast";
import {
    batchAddKnowledgeFileTagsApi,
    copyLibDatabase,
    createFileLib,
    createKnowledgeFolderApi,
    createKnowledgeTagApi,
    deleteFile,
    deleteFileLib,
    deleteKnowledgeFolderApi,
    getKnowledgeTagsApi,
    moveKnowledgeItemsApi,
    readFileLibDatabase,
    readKnowledgeDirListApi,
    renameKnowledgeFolderApi,
    retryKnowledgeFileApi,
    updateKnowledge,
    updateKnowledgeFileTagsApi,
} from "@/controllers/API";
import { getKnowledgeModelConfig } from "@/controllers/API/finetune";
import { captureAndAlertRequestErrorHoc } from "@/controllers/request";
import { cn } from "@/util/utils";
import {
    ChevronDown,
    ChevronRight,
    CircleAlert,
    Copy,
    Edit,
    Funnel,
    Folder,
    FolderPlus,
    Grid2X2,
    List,
    MoreHorizontal,
    Move,
    Plus,
    RotateCw,
    Settings,
    Share2,
    Tag,
    Trash2,
    Upload,
    X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useModel } from "../ModelPage/manage";
import { ModelSelect } from "../ModelPage/manage/tabs/WorkbenchModel";
import { StatusIndicator } from "./components/Files";
import Paragraphs from "./components/Paragraphs";

type KnowledgeSpace = {
    id: number;
    name: string;
    description?: string;
    model?: string | number;
    writeable?: boolean;
    create_time?: string;
};

type KnowledgeFolderItem = {
    name: string;
    full_path: string;
    file_num?: number;
    success_file_num?: number;
    update_time?: string;
};

type KnowledgeFileItem = {
    id: number;
    file_name: string;
    suffix?: string;
    status: number;
    remark?: string;
    update_time?: string;
    file_size?: number;
    tags?: Array<{ id: number; name: string }>;
};

type KnowledgeTag = {
    id: number;
    name: string;
};

const STATUS_OPTIONS = [
    { value: 2, label: "已完成" },
    { value: 1, label: "解析中" },
    { value: 3, label: "解析失败" },
    { value: 6, label: "超时" },
];

const formatFileSize = (size?: number) => {
    if (size === undefined || size === null) return "-";
    if (size < 1024) return `${size}B`;
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(2)}KB`;
    return `${(size / 1024 / 1024).toFixed(2)}MB`;
};

const joinPath = (base: string, name: string) => [base, name].filter(Boolean).join("/");

const splitPath = (path: string) => path ? path.split("/").filter(Boolean) : [];

type WorkspaceMode = "normal" | "personal";

const WORKSPACE_CONFIG = {
    normal: {
        knowledgeType: 0,
        routeBase: "/filelib",
        uploadBase: "/filelib/upload",
        showQaEntry: true,
        spaceTitle: "知识空间",
        createSpaceTitle: "新建知识空间",
        spacePlaceholder: "知识空间名称",
        emptyText: "暂无知识空间，请先创建",
        fallbackName: "知识库",
    },
    personal: {
        knowledgeType: 2,
        routeBase: "/personal-knowledge",
        uploadBase: "/personal-knowledge/upload",
        showQaEntry: false,
        spaceTitle: "知识空间",
        createSpaceTitle: "新建个人知识库",
        spacePlaceholder: "个人知识库名称",
        emptyText: "暂无个人知识库，请先创建",
        fallbackName: "个人知识库",
    },
} as const;

function SimpleDialog({
    open,
    title,
    placeholder,
    initialValue = "",
    confirmText = "确定",
    forceLight = false,
    onOpenChange,
    onConfirm,
}: {
    open: boolean;
    title: string;
    placeholder: string;
    initialValue?: string;
    confirmText?: string;
    forceLight?: boolean;
    onOpenChange: (open: boolean) => void;
    onConfirm: (value: string) => void;
}) {
    const [value, setValue] = useState(initialValue);

    useEffect(() => {
        if (open) setValue(initialValue);
    }, [initialValue, open]);

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className={cn("sm:max-w-[420px]", forceLight && "knowledge-workspace-force-light")}>
                <DialogHeader>
                    <DialogTitle>{title}</DialogTitle>
                    <DialogDescription className="sr-only">{placeholder}</DialogDescription>
                </DialogHeader>
                <Input value={value} maxLength={200} placeholder={placeholder} onChange={e => setValue(e.target.value)} />
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>取消</Button>
                    <Button onClick={() => onConfirm(value.trim())}>{confirmText}</Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

function KnowledgeSpaceSettingsDialog({
    open,
    space,
    spaces,
    forceLight = false,
    onOpenChange,
    onSave,
}: {
    open: boolean;
    space: KnowledgeSpace | null;
    spaces: KnowledgeSpace[];
    forceLight?: boolean;
    onOpenChange: (open: boolean) => void;
    onSave: (data: { name: string; description: string; modelId: string }) => Promise<void>;
}) {
    const { embeddings, isLoading } = useModel();
    const { message } = useToast();
    const [name, setName] = useState("");
    const [description, setDescription] = useState("");
    const [modelId, setModelId] = useState("");
    const [submitting, setSubmitting] = useState(false);
    const [modelChanged, setModelChanged] = useState(false);

    useEffect(() => {
        if (!open || !space) return;
        setName(space.name || "");
        setDescription(space.description || "");
        setModelId(space.model ? String(space.model) : "");
        setModelChanged(false);

        if (!space.model) {
            getKnowledgeModelConfig().then(config => {
                setModelId(config.embedding_model_id ? String(config.embedding_model_id) : "");
            }).catch(() => {
                message({ variant: "error", description: "加载模型配置失败" });
            });
        }
    }, [message, open, space]);

    useEffect(() => {
        if (open) return;
        setSubmitting(false);
        setModelChanged(false);
    }, [open]);

    const handleSubmit = async () => {
        if (!space) return;
        const nextName = name.trim();
        const nextDescription = description.trim();

        if (!nextName) return message({ variant: "error", description: "请输入知识库名称" });
        if (nextName.length > 200) return message({ variant: "error", description: "知识库名称不能超过 200 个字符" });
        if (nextDescription.length > 200) return message({ variant: "error", description: "知识库描述不能超过 200 个字符" });
        if (!modelId) return message({ variant: "error", description: "请选择 embedding 模型" });
        if (spaces.some(item => item.id !== space.id && item.name === nextName)) {
            return message({ variant: "error", description: "知识库名称已存在" });
        }

        setSubmitting(true);
        try {
            await onSave({ name: nextName, description: nextDescription, modelId });
            onOpenChange(false);
        } finally {
            setSubmitting(false);
        }
    };

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className={cn("sm:max-w-[625px]", forceLight && "knowledge-workspace-force-light")}>
                <DialogHeader>
                    <DialogTitle>知识库设置</DialogTitle>
                    <DialogDescription className="sr-only">修改知识库名称、描述和 embedding 模型。</DialogDescription>
                </DialogHeader>
                <div className="flex flex-col gap-4 py-2">
                    {space && (
                        <div className="space-y-4">
                            <div className="grid grid-cols-[220px_1fr] items-center gap-6">
                                <label className="bisheng-label text-sm text-gray-500">知识库ID</label>
                                <div className="text-sm">{space.id}</div>
                            </div>
                            <div className="grid grid-cols-[220px_1fr] items-center gap-6">
                                <label className="bisheng-label text-sm text-gray-500">创建时间</label>
                                <div className="text-sm">{space.create_time ? space.create_time.replace("T", " ") : "-"}</div>
                            </div>
                        </div>
                    )}
                    <div>
                        <label htmlFor="workspace-knowledge-name" className="bisheng-label">知识库名称</label>
                        <span className="text-red-500">*</span>
                        <Input
                            id="workspace-knowledge-name"
                            value={name}
                            maxLength={200}
                            placeholder="请输入知识库名称"
                            onChange={event => setName(event.target.value)}
                        />
                    </div>
                    <div>
                        <label htmlFor="workspace-knowledge-desc" className="bisheng-label">知识库描述</label>
                        <Textarea
                            id="workspace-knowledge-desc"
                            value={description}
                            rows={8}
                            maxLength={200}
                            placeholder="请输入知识库描述"
                            onChange={event => setDescription(event.target.value)}
                        />
                    </div>
                    <div>
                        <label htmlFor="workspace-knowledge-model" className="bisheng-label">知识库embedding模型选择</label>
                        {isLoading ? (
                            <div className="flex items-center gap-2 rounded-md border bg-gray-50 p-3">
                                <LoadIcon className="size-4 animate-spin" />
                                <span className="text-sm text-gray-600">加载模型列表中</span>
                            </div>
                        ) : embeddings.length > 0 ? (
                            <ModelSelect
                                key={`workspace-model-select-${modelId}`}
                                label=""
                                close
                                value={modelId}
                                options={embeddings}
                                onChange={(value) => {
                                    setModelId(value);
                                    setModelChanged(true);
                                }}
                            />
                        ) : (
                            <div className="rounded-md border bg-gray-50 p-3 text-sm text-gray-600">暂无可用模型</div>
                        )}
                        {modelChanged && (
                            <p className="mt-1 flex items-center gap-1 text-sm text-red-500">
                                <CircleAlert className="size-4" />
                                embedding 模型变更后将触发知识库重建
                            </p>
                        )}
                    </div>
                </div>
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>取消</Button>
                    <Button onClick={handleSubmit} disabled={submitting}>
                        {submitting && <LoadIcon className="mr-1 size-4 animate-spin" />}
                        确认
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

function KnowledgeTagDialog({
    open,
    tags,
    title = "打标签",
    initialTagIds = [],
    forceLight = false,
    onOpenChange,
    onSave,
}: {
    open: boolean;
    tags: KnowledgeTag[];
    title?: string;
    initialTagIds?: number[];
    forceLight?: boolean;
    onOpenChange: (open: boolean) => void;
    onSave: (tagIds: number[], newTagName: string) => void | Promise<void>;
}) {
    const [selected, setSelected] = useState<number[]>([]);
    const [newName, setNewName] = useState("");

    useEffect(() => {
        if (open) {
            setSelected(initialTagIds);
            setNewName("");
        }
    }, [initialTagIds, open]);

    const toggle = (id: number) => {
        setSelected(prev => prev.includes(id) ? prev.filter(item => item !== id) : [...prev, id]);
    };

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className={cn("sm:max-w-[520px]", forceLight && "knowledge-workspace-force-light")}>
                <DialogHeader>
                    <DialogTitle>{title}</DialogTitle>
                    <DialogDescription className="sr-only">为所选文件选择已有标签或新建标签。</DialogDescription>
                </DialogHeader>
                <div className="space-y-4">
                    <div className="flex max-h-52 flex-wrap gap-2 overflow-y-auto">
                        {tags.map(tag => (
                            <button
                                key={tag.id}
                                type="button"
                                className={cn(
                                    "rounded-md border px-2 py-1 text-sm",
                                    selected.includes(tag.id) ? "border-primary bg-primary text-primary-foreground" : "border-input bg-background"
                                )}
                                onClick={() => toggle(tag.id)}
                            >
                                {tag.name}
                            </button>
                        ))}
                        {!tags.length && <span className="text-sm text-muted-foreground">暂无标签</span>}
                    </div>
                    <Input value={newName} maxLength={32} placeholder="新建标签" onChange={e => setNewName(e.target.value)} />
                </div>
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>取消</Button>
                    <Button onClick={() => onSave(selected, newName.trim())}>保存</Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

function FileTagBadges({ tags, className }: { tags?: Array<{ id: number; name: string }>; className?: string }) {
    if (!tags?.length) return <span className="text-muted-foreground">-</span>;

    return (
        <div className={cn("flex max-h-20 flex-wrap gap-1 overflow-y-auto pr-1", className)}>
            {tags.map(tag => <Badge key={tag.id}>{tag.name}</Badge>)}
        </div>
    );
}

export default function KnowledgeWorkspace({ mode = "normal" }: { mode?: WorkspaceMode }) {
    const navigate = useNavigate();
    const { id } = useParams();
    const [searchParams] = useSearchParams();
    const currentPath = searchParams.get("path") || "";
    const { message } = useToast();
    const config = WORKSPACE_CONFIG[mode];
    const isPersonalMode = mode === "personal";
    const forceLightClass = isPersonalMode ? "knowledge-workspace-force-light" : "";

    const [spaces, setSpaces] = useState<KnowledgeSpace[]>([]);
    const [spacesLoading, setSpacesLoading] = useState(false);
    const [selectedSpaceId, setSelectedSpaceId] = useState<number | undefined>(id ? Number(id) : undefined);
    const selectedSpace = useMemo(() => spaces.find(item => item.id === selectedSpaceId), [selectedSpaceId, spaces]);

    const [folders, setFolders] = useState<KnowledgeFolderItem[]>([]);
    const [files, setFiles] = useState<KnowledgeFileItem[]>([]);
    const [writeable, setWriteable] = useState(false);
    const [dirLoading, setDirLoading] = useState(false);
    const [page, setPage] = useState(1);
    const [pageSize] = useState(20);
    const [total, setTotal] = useState(0);
    const [keyword, setKeyword] = useState("");
    const [statusFilters, setStatusFilters] = useState<number[]>([]);
    const [tagFilters, setTagFilters] = useState<number[]>([]);
    const [tags, setTags] = useState<KnowledgeTag[]>([]);
    const [tagsLoaded, setTagsLoaded] = useState(false);
    const [tagKeyword, setTagKeyword] = useState("");
    const [viewMode, setViewMode] = useState<"list" | "card">("list");
    const [selectedFiles, setSelectedFiles] = useState<number[]>([]);
    const [selectedFolders, setSelectedFolders] = useState<string[]>([]);
    const [previewFileId, setPreviewFileId] = useState<number | null>(null);

    const [spaceDialogOpen, setSpaceDialogOpen] = useState(false);
    const [settingsSpace, setSettingsSpace] = useState<KnowledgeSpace | null>(null);
    const [folderDialogOpen, setFolderDialogOpen] = useState(false);
    const [renameFolder, setRenameFolder] = useState<KnowledgeFolderItem | null>(null);
    const [moveOpen, setMoveOpen] = useState(false);
    const [moveTargetPath, setMoveTargetPath] = useState("");
    const [tagDialogOpen, setTagDialogOpen] = useState(false);
    const [tagDialogMode, setTagDialogMode] = useState<"single" | "batch">("batch");
    const [currentTagFile, setCurrentTagFile] = useState<KnowledgeFileItem | null>(null);

    const pathParts = splitPath(currentPath);
    const isSearching = !!keyword.trim() || !!statusFilters.length || !!tagFilters.length;
    const tagDialogInitialTagIds = useMemo(
        () => tagDialogMode === "single" ? (currentTagFile?.tags || []).map(tag => tag.id) : [],
        [currentTagFile, tagDialogMode]
    );
    const filteredTags = useMemo(() => {
        const normalized = tagKeyword.trim().toLowerCase();
        if (!normalized) return tags;
        return tags.filter(tag => tag.name.toLowerCase().includes(normalized));
    }, [tagKeyword, tags]);

    const loadSpaces = useCallback(() => {
        setSpacesLoading(true);
        captureAndAlertRequestErrorHoc(
            readFileLibDatabase({ page: 1, pageSize: 100, name: "", type: config.knowledgeType })
                .then(res => {
                    const list = res.data || [];
                    setSpaces(list);
                    if (!id && list.length) {
                        navigate(`${config.routeBase}/${list[0].id}`, { replace: true });
                        setSelectedSpaceId(list[0].id);
                    } else if (id) {
                        setSelectedSpaceId(Number(id));
                    }
                })
                .finally(() => setSpacesLoading(false))
        );
    }, [config.knowledgeType, config.routeBase, id, navigate]);

    const loadTags = useCallback((knowledgeId: number) => {
        captureAndAlertRequestErrorHoc(getKnowledgeTagsApi(knowledgeId).then(res => {
            setTags(res || []);
            setTagsLoaded(true);
        }));
    }, []);

    const ensureTags = useCallback((knowledgeId?: number) => {
        if (!knowledgeId || tagsLoaded) return;
        loadTags(knowledgeId);
    }, [loadTags, tagsLoaded]);

    const loadDirectory = useCallback(() => {
        if (!selectedSpaceId) return;
        setDirLoading(true);
        captureAndAlertRequestErrorHoc(
            readKnowledgeDirListApi({
                id: selectedSpaceId,
                page,
                pageSize,
                currentPath,
                name: keyword,
                status: statusFilters,
                tag_ids: tagFilters,
            }).then(res => {
                setFolders(res.folders || []);
                setFiles(res.files || []);
                setTotal(res.total || 0);
                setWriteable(!!res.writeable);
            }).finally(() => setDirLoading(false))
        );
    }, [currentPath, keyword, page, pageSize, selectedSpaceId, statusFilters, tagFilters]);

    useEffect(() => {
        loadSpaces();
    }, [loadSpaces]);

    useEffect(() => {
        if (!selectedSpaceId) return;
        loadDirectory();
    }, [loadDirectory, selectedSpaceId]);

    useEffect(() => {
        setPreviewFileId(null);
        setTags([]);
        setTagsLoaded(false);
        setTagKeyword("");
    }, [selectedSpaceId, currentPath]);

    const enterPath = (nextPath: string, knowledgeId = selectedSpaceId) => {
        if (!knowledgeId) return;
        const suffix = nextPath ? `?path=${encodeURIComponent(nextPath)}` : "";
        navigate(`${config.routeBase}/${knowledgeId}${suffix}`);
        setPage(1);
        setKeyword("");
        setStatusFilters([]);
        setTagFilters([]);
        setSelectedFiles([]);
        setSelectedFolders([]);
    };

    const toggleFile = (fileId: number) => {
        setSelectedFiles(prev => prev.includes(fileId) ? prev.filter(item => item !== fileId) : [...prev, fileId]);
    };

    const toggleFolder = (folderPath: string) => {
        setSelectedFolders(prev => prev.includes(folderPath) ? prev.filter(item => item !== folderPath) : [...prev, folderPath]);
    };

    const selectedCount = selectedFiles.length + selectedFolders.length;
    const currentFileIds = useMemo(() => files.map(file => file.id), [files]);
    const currentFolderPaths = useMemo(() => folders.map(folder => folder.full_path), [folders]);
    const currentPageItemCount = currentFileIds.length + currentFolderPaths.length;
    const allCurrentPageSelected = currentPageItemCount > 0
        && currentFileIds.every(fileId => selectedFiles.includes(fileId))
        && currentFolderPaths.every(folderPath => selectedFolders.includes(folderPath));
    const someCurrentPageSelected = currentFileIds.some(fileId => selectedFiles.includes(fileId))
        || currentFolderPaths.some(folderPath => selectedFolders.includes(folderPath));

    const toggleCurrentPageSelection = () => {
        if (allCurrentPageSelected) {
            setSelectedFiles(prev => prev.filter(fileId => !currentFileIds.includes(fileId)));
            setSelectedFolders(prev => prev.filter(folderPath => !currentFolderPaths.includes(folderPath)));
            return;
        }

        setSelectedFiles(prev => Array.from(new Set([...prev, ...currentFileIds])));
        setSelectedFolders(prev => Array.from(new Set([...prev, ...currentFolderPaths])));
    };

    const clearSelection = () => {
        setSelectedFiles([]);
        setSelectedFolders([]);
    };

    const reloadAfterMutation = () => {
        setSelectedFiles([]);
        setSelectedFolders([]);
        loadSpaces();
        loadDirectory();
    };

    const handleCreateSpace = async (name: string) => {
        if (!name) return message({ variant: "error", description: `请输入${config.spacePlaceholder}` });
        const modelConfig = await getKnowledgeModelConfig();
        await captureAndAlertRequestErrorHoc(
            createFileLib({
                name,
                description: name,
                model: modelConfig.embedding_model_id,
                type: WORKSPACE_CONFIG[mode].knowledgeType,
            }).then(res => {
                setSpaceDialogOpen(false);
                loadSpaces();
                if (res?.id) enterPath("", res.id);
            })
        );
    };

    const getCopyName = (space: KnowledgeSpace) => {
        const rawBase = `${space.name} 副本`.slice(0, 196);
        if (!spaces.some(item => item.name === rawBase)) return rawBase;

        for (let index = 2; index < 1000; index += 1) {
            const suffix = ` ${index}`;
            const nextName = `${rawBase.slice(0, 200 - suffix.length)}${suffix}`;
            if (!spaces.some(item => item.name === nextName)) return nextName;
        }

        return `${space.name.slice(0, 180)} 副本 ${Date.now().toString().slice(-8)}`;
    };

    const handleCopySpace = async (space: KnowledgeSpace) => {
        const nextName = getCopyName(space);
        await captureAndAlertRequestErrorHoc(
            copyLibDatabase(space.id, nextName).then(() => {
                message({ variant: "success", description: "复制成功" });
                loadSpaces();
            })
        );
    };

    const handleSaveSpaceSettings = async ({ name, description, modelId }: { name: string; description: string; modelId: string }) => {
        if (!settingsSpace) return;
        await captureAndAlertRequestErrorHoc(
            updateKnowledge({
                knowledge_id: settingsSpace.id,
                knowledge_name: name,
                description,
                model_id: modelId,
                model_type: "embedding",
            }).then(() => {
                message({ variant: "success", description: "保存成功" });
                loadSpaces();
                if (settingsSpace.id === selectedSpaceId) loadDirectory();
            })
        );
    };

    const handleDeleteSpace = async (space: KnowledgeSpace) => {
        const ok = await bsConfirm({
            title: "删除知识空间",
            desc: `确定删除「${space.name}」吗？`,
        });
        if (!ok) return;
        await captureAndAlertRequestErrorHoc(deleteFileLib(space.id).then(() => {
            setSelectedSpaceId(undefined);
            navigate(config.routeBase, { replace: true });
            loadSpaces();
        }));
    };

    const handleCreateFolder = async (name: string) => {
        if (!selectedSpaceId || !name) return;
        await captureAndAlertRequestErrorHoc(createKnowledgeFolderApi(selectedSpaceId, name, currentPath).then(() => {
            setFolderDialogOpen(false);
            loadDirectory();
        }));
    };

    const handleRenameFolder = async (name: string) => {
        if (!selectedSpaceId || !renameFolder || !name) return;
        await captureAndAlertRequestErrorHoc(renameKnowledgeFolderApi(selectedSpaceId, renameFolder.full_path, name).then(() => {
            setRenameFolder(null);
            loadDirectory();
        }));
    };

    const handleDeleteFolders = async (paths: string[]) => {
        if (!selectedSpaceId || !paths.length) return;
        const ok = await bsConfirm({
            title: "删除目录",
            desc: "目录及其子目录中的文件会一起删除，确定继续吗？",
        });
        if (!ok) return;
        for (const path of paths) {
            await deleteKnowledgeFolderApi(selectedSpaceId, path);
        }
        reloadAfterMutation();
    };

    const handleDeleteFiles = async (fileIds: number[]) => {
        if (!fileIds.length) return;
        const ok = await bsConfirm({
            title: "删除文件",
            desc: `确定删除 ${fileIds.length} 个文件吗？`,
        });
        if (!ok) return;
        await Promise.all(fileIds.map(fileId => deleteFile(fileId)));
        reloadAfterMutation();
    };

    const handleBatchDelete = async () => {
        if (!selectedFiles.length && !selectedFolders.length) return;
        const ok = await bsConfirm({
            title: "删除所选项",
            desc: "所选目录及其子目录中的文件会一起删除，确定继续吗？",
        });
        if (!ok) return;
        await Promise.all(selectedFiles.map(fileId => deleteFile(fileId)));
        if (selectedSpaceId) {
            for (const path of selectedFolders) {
                await deleteKnowledgeFolderApi(selectedSpaceId, path);
            }
        }
        reloadAfterMutation();
    };

    const handleMove = async (targetPath = moveTargetPath) => {
        if (!selectedSpaceId) return;
        await captureAndAlertRequestErrorHoc(moveKnowledgeItemsApi(
            selectedSpaceId,
            selectedFiles,
            selectedFolders,
            targetPath.trim()
        ).then(() => {
            setMoveOpen(false);
            setMoveTargetPath("");
            reloadAfterMutation();
        }));
    };

    const openSingleTagDialog = (file: KnowledgeFileItem) => {
        setTagDialogMode("single");
        setCurrentTagFile(file);
        ensureTags(selectedSpaceId);
        setTagDialogOpen(true);
    };

    const openBatchTagDialog = () => {
        setTagDialogMode("batch");
        setCurrentTagFile(null);
        ensureTags(selectedSpaceId);
        setTagDialogOpen(true);
    };

    const handleSaveTags = async (tagIds: number[], newTagName: string) => {
        if (!selectedSpaceId) return;
        await captureAndAlertRequestErrorHoc((async () => {
            const nextTagIds = [...tagIds];
            const normalizedName = newTagName.trim();
            if (normalizedName) {
                const existed = tags.find(tag => tag.name === normalizedName);
                if (existed) {
                    if (!nextTagIds.includes(existed.id)) nextTagIds.push(existed.id);
                } else {
                    const created: any = await createKnowledgeTagApi(selectedSpaceId, normalizedName);
                    const newTag = created?.data || created;
                    if (newTag?.id && !nextTagIds.includes(newTag.id)) nextTagIds.push(newTag.id);
                }
            }

            if (tagDialogMode === "single" && currentTagFile) {
                await updateKnowledgeFileTagsApi(selectedSpaceId, currentTagFile.id, nextTagIds);
            } else {
                if (!selectedFiles.length || !nextTagIds.length) return;
                await batchAddKnowledgeFileTagsApi(selectedSpaceId, selectedFiles, nextTagIds);
            }

            setTagDialogOpen(false);
            setCurrentTagFile(null);
            reloadAfterMutation();
            loadTags(selectedSpaceId);
        })());
    };

    const handleRetry = async () => {
        const retryFiles = files.filter(item => selectedFiles.includes(item.id));
        if (!retryFiles.length) return;
        await captureAndAlertRequestErrorHoc(retryKnowledgeFileApi({
            knowledge_id: selectedSpaceId,
            file_objs: retryFiles,
        }).then(reloadAfterMutation));
    };

    const uploadUrl = selectedSpaceId
        ? `${config.uploadBase}/${selectedSpaceId}${currentPath ? `?path=${encodeURIComponent(currentPath)}` : ""}`
        : config.routeBase;

    const handleShare = async () => {
        try {
            await navigator.clipboard.writeText(window.location.href);
            message({ variant: "success", description: "链接已复制" });
        } catch {
            message({ variant: "error", description: "复制链接失败" });
        }
    };

    if (previewFileId) {
        return (
            <div className={cn("h-full bg-background", isPersonalMode && "knowledge-workspace-force-light")}>
                <Paragraphs fileId={previewFileId} onBack={() => setPreviewFileId(null)} personalMode={isPersonalMode} />
            </div>
        );
    }

    return (
        <div className={cn(
            "relative flex h-full min-h-0 w-full overflow-hidden bg-background-main text-foreground",
            isPersonalMode && "knowledge-workspace-force-light"
        )}>
            <aside className="flex w-[280px] shrink-0 flex-col border-r bg-background">
                <div className="border-b p-4">
                    <div className="mb-3 flex items-center justify-between">
                        {config.showQaEntry ? (
                            <div className="flex rounded-md bg-primary p-1">
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    className="h-8 bg-background px-3 text-foreground hover:bg-background"
                                    onClick={() => navigate(config.routeBase)}
                                >
                                    文档知识库
                                </Button>
                                <Button
                                    size="sm"
                                    variant="ghost"
                                    className="h-8 px-3 text-primary-foreground hover:bg-primary/90 hover:text-primary-foreground"
                                    onClick={() => navigate("/filelib/qalib")}
                                >
                                    QA知识库
                                </Button>
                            </div>
                        ) : (
                            <div className="font-semibold">{config.spaceTitle}</div>
                        )}
                        <Button size="sm" variant="outline" onClick={() => setSpaceDialogOpen(true)}>
                            <Plus className="mr-1 size-4" />创建
                        </Button>
                    </div>
                </div>
                <div className="flex-1 overflow-y-auto p-2">
                    <div className="px-3 pb-2 pt-1 text-xs text-muted-foreground">我创建的</div>
                    {spacesLoading && <div className="flex justify-center py-8"><LoadingIcon /></div>}
                    {!spacesLoading && spaces.map(space => (
                        <div
                            key={space.id}
                            className={cn(
                                "group mb-1 flex cursor-pointer items-center justify-between rounded-md px-3 py-2",
                                selectedSpaceId === space.id ? "bg-primary/10 text-primary" : "hover:bg-muted"
                            )}
                            onClick={() => enterPath("", space.id)}
                        >
                            <div className="min-w-0">
                                <div className="truncate text-sm font-medium">{space.name}</div>
                                {space.description && <div className="truncate text-xs text-muted-foreground">{space.description}</div>}
                            </div>
                            <DropdownMenu>
                                <DropdownMenuTrigger asChild>
                                    <Button size="icon" variant="ghost" className="size-7 opacity-0 group-hover:opacity-100" onClick={e => e.stopPropagation()}>
                                        <MoreHorizontal className="size-4" />
                                    </Button>
                                </DropdownMenuTrigger>
                                <DropdownMenuContent align="end" className={cn("w-36", forceLightClass)}>
                                    <DropdownMenuItem onClick={() => handleCopySpace(space)}>
                                        <Copy className="mr-2 size-4" />复制
                                    </DropdownMenuItem>
                                    <DropdownMenuItem onClick={() => setSettingsSpace(space)}>
                                        <Settings className="mr-2 size-4" />设置
                                    </DropdownMenuItem>
                                    <DropdownMenuItem className="text-red-600" onClick={() => handleDeleteSpace(space)}>
                                        <Trash2 className="mr-2 size-4" />删除
                                    </DropdownMenuItem>
                                </DropdownMenuContent>
                            </DropdownMenu>
                        </div>
                    ))}
                    {!spacesLoading && !spaces.length && (
                        <div className="px-3 py-8 text-center text-sm text-muted-foreground">{config.emptyText}</div>
                    )}
                </div>
            </aside>

            <main className="flex min-w-0 flex-1 flex-col">
                <div className="border-b bg-background px-5 py-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="flex min-w-0 items-center gap-1 text-sm">
                            <button className="font-medium text-primary" onClick={() => enterPath("")}>{selectedSpace?.name || config.fallbackName}</button>
                            {pathParts.map((part, index) => {
                                const partPath = pathParts.slice(0, index + 1).join("/");
                                return (
                                    <span key={partPath} className="flex items-center gap-1">
                                        <ChevronRight className="size-4 text-muted-foreground" />
                                        <button className="max-w-[180px] truncate hover:text-primary" onClick={() => enterPath(partPath)}>{part}</button>
                                    </span>
                                );
                            })}
                        </div>
                        <div className="flex items-center gap-2">
                            <Button variant="ghost" size="sm" onClick={handleShare} disabled={!selectedSpaceId}>
                                <Share2 className="mr-1 size-4" />分享
                            </Button>
                        </div>
                    </div>
                    <div className="mt-4 flex items-center gap-2">
                        <div className="relative min-w-[260px] flex-1">
                            <SearchInput
                                value={keyword}
                                placeholder="搜索文件名称"
                                inputClassName="pr-28"
                                onChange={e => { setKeyword(e.target.value); setPage(1); }}
                            />
                            <DropdownMenu onOpenChange={(open) => open && ensureTags(selectedSpaceId)}>
                                <DropdownMenuTrigger asChild>
                                    <Button
                                        type="button"
                                        variant="ghost"
                                        size="sm"
                                        className={cn(
                                            "absolute right-1 top-1 h-6 gap-1 px-2 text-sm",
                                            tagFilters.length ? "text-primary" : "text-muted-foreground"
                                        )}
                                    >
                                        <Tag className="size-4" />
                                        标签
                                        <ChevronDown className="size-3" />
                                    </Button>
                                </DropdownMenuTrigger>
                                <DropdownMenuContent align="end" sideOffset={8} className={cn("w-64 rounded-lg p-2 shadow-lg", forceLightClass)}>
                                    <div className="pb-2">
                                        <Input
                                            value={tagKeyword}
                                            placeholder="搜索标签名称"
                                            className="h-9 rounded-md bg-background"
                                            onChange={e => setTagKeyword(e.target.value)}
                                        />
                                    </div>
                                    <div className="max-h-64 space-y-1 overflow-y-auto pr-1">
                                        {filteredTags.length ? filteredTags.map(tag => (
                                            <DropdownMenuCheckboxItem
                                                key={tag.id}
                                                checked={tagFilters.includes(tag.id)}
                                                className={cn(
                                                    "h-9 rounded-md text-sm",
                                                    tagFilters.includes(tag.id) && "bg-primary/10 text-primary"
                                                )}
                                                onSelect={event => event.preventDefault()}
                                                onCheckedChange={() => {
                                                    setPage(1);
                                                    setTagFilters(prev => prev.includes(tag.id) ? prev.filter(item => item !== tag.id) : [...prev, tag.id]);
                                                }}
                                            >
                                                {tag.name}
                                            </DropdownMenuCheckboxItem>
                                        )) : <div className="rounded-md px-3 py-6 text-center text-sm text-muted-foreground">{tags.length ? "没有匹配的标签" : "暂无标签"}</div>}
                                    </div>
                                    {!!tagFilters.length && (
                                        <>
                                            <DropdownMenuSeparator className="my-2" />
                                            <DropdownMenuItem className="h-9 rounded-md text-sm text-muted-foreground" onClick={() => { setTagFilters([]); setPage(1); }}>
                                                清空标签筛选
                                            </DropdownMenuItem>
                                        </>
                                    )}
                                </DropdownMenuContent>
                            </DropdownMenu>
                        </div>
                        <Button size="icon" variant={viewMode === "list" ? "default" : "outline"} className="size-8" onClick={() => setViewMode("list")}><List className="size-4" /></Button>
                        <Button size="icon" variant={viewMode === "card" ? "default" : "outline"} className="size-8" onClick={() => setViewMode("card")}><Grid2X2 className="size-4" /></Button>
                        <DropdownMenu>
                            <DropdownMenuTrigger asChild>
                                <Button size="icon" variant={statusFilters.length ? "default" : "outline"} className="size-8">
                                    <Funnel className="size-4" />
                                </Button>
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" sideOffset={8} className={cn("w-40 rounded-lg p-2 shadow-lg", forceLightClass)}>
                                <DropdownMenuLabel className="px-2 pb-2 pt-1 text-xs font-medium text-muted-foreground">解析状态</DropdownMenuLabel>
                                {STATUS_OPTIONS.map(option => (
                                    <DropdownMenuCheckboxItem
                                        key={option.value}
                                        checked={statusFilters.includes(option.value)}
                                        className="h-9 rounded-md text-sm"
                                        onSelect={event => event.preventDefault()}
                                        onCheckedChange={() => {
                                            setPage(1);
                                            setStatusFilters(prev => prev.includes(option.value) ? prev.filter(item => item !== option.value) : [...prev, option.value]);
                                        }}
                                    >
                                        {option.label}
                                    </DropdownMenuCheckboxItem>
                                ))}
                                {!!statusFilters.length && (
                                    <>
                                            <DropdownMenuSeparator />
                                            <DropdownMenuItem className="h-9 rounded-md text-sm text-muted-foreground" onClick={() => { setStatusFilters([]); setPage(1); }}>
                                                清空状态筛选
                                            </DropdownMenuItem>
                                    </>
                                )}
                            </DropdownMenuContent>
                        </DropdownMenu>
                        <DropdownMenu>
                            <DropdownMenuTrigger asChild>
                                <Button disabled={!writeable || !selectedSpaceId}>
                                    <Plus className="mr-1 size-4" />新增
                                </Button>
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" className={cn("w-36", forceLightClass)}>
                                <DropdownMenuItem onClick={() => setFolderDialogOpen(true)}>
                                    <FolderPlus className="mr-2 size-4" />新建目录
                                </DropdownMenuItem>
                                <DropdownMenuItem onClick={() => navigate(uploadUrl)}>
                                    <Upload className="mr-2 size-4" />上传文件
                                </DropdownMenuItem>
                            </DropdownMenuContent>
                        </DropdownMenu>
                    </div>
                    {isSearching && (
                        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
                            {!!keyword.trim() && <Badge>关键词：{keyword}</Badge>}
                            {statusFilters.map(status => <Badge key={status}>状态：{STATUS_OPTIONS.find(item => item.value === status)?.label || status}</Badge>)}
                            {tagFilters.map(tagId => <Badge key={tagId}>标签：{tags.find(item => item.id === tagId)?.name || tagId}</Badge>)}
                            <Button variant="ghost" size="sm" onClick={() => { setKeyword(""); setStatusFilters([]); setTagFilters([]); setPage(1); }}>
                                <X className="mr-1 size-4" />清空
                            </Button>
                        </div>
                    )}
                    {!!selectedCount && (
                        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-md bg-primary/5 px-3 py-2 text-sm">
                            <span>已选 {selectedFiles.length} 个文件、{selectedFolders.length} 个目录</span>
                            <Button size="sm" variant="outline" onClick={() => { setMoveTargetPath(""); setMoveOpen(true); }} disabled={!writeable}><Move className="mr-1 size-4" />移动</Button>
                            <Button size="sm" variant="outline" onClick={openBatchTagDialog} disabled={!writeable || !selectedFiles.length}><Tag className="mr-1 size-4" />打标签</Button>
                            <Button size="sm" variant="outline" onClick={handleRetry} disabled={!writeable || !selectedFiles.length}><RotateCw className="mr-1 size-4" />重试</Button>
                            <Button size="sm" variant="outline" className="text-red-600" onClick={handleBatchDelete} disabled={!writeable}><Trash2 className="mr-1 size-4" />删除</Button>
                            <Button size="sm" variant="ghost" onClick={clearSelection}>取消选择</Button>
                        </div>
                    )}
                </div>

                <div className="min-h-0 flex-1 overflow-y-auto p-5">
                    {dirLoading && <div className="flex h-56 items-center justify-center"><LoadingIcon /></div>}
                    {!dirLoading && !selectedSpaceId && (
                        <div className="flex h-56 flex-col items-center justify-center gap-3 text-muted-foreground">
                            <Folder className="size-10" />
                            <span>{config.emptyText}</span>
                        </div>
                    )}
                    {!dirLoading && selectedSpaceId && viewMode === "list" && (
                        <div className="overflow-hidden rounded-md border bg-background">
                            <Table>
                                <TableHeader>
                                    <TableRow>
                                        <TableHead className="w-10">
                                            <Checkbox
                                                checked={allCurrentPageSelected || (someCurrentPageSelected ? "indeterminate" : false)}
                                                disabled={currentPageItemCount === 0}
                                                onCheckedChange={toggleCurrentPageSelection}
                                            />
                                        </TableHead>
                                        <TableHead>名称</TableHead>
                                        <TableHead>状态</TableHead>
                                        <TableHead>标签</TableHead>
                                        <TableHead>大小</TableHead>
                                        <TableHead>更新时间</TableHead>
                                        <TableHead className="w-16">操作</TableHead>
                                    </TableRow>
                                </TableHeader>
                                <TableBody>
                                    {folders.map(folder => (
                                        <TableRow key={folder.full_path}>
                                            <TableCell><Checkbox checked={selectedFolders.includes(folder.full_path)} onCheckedChange={() => toggleFolder(folder.full_path)} /></TableCell>
                                            <TableCell>
                                                <button className="flex min-w-0 items-center gap-2 text-left" onClick={() => enterPath(folder.full_path)}>
                                                    <Folder className="size-5 text-amber-500" />
                                                    <span className="truncate font-medium">{folder.name}</span>
                                                </button>
                                            </TableCell>
                                            <TableCell><span className="text-sm text-muted-foreground">{folder.success_file_num || 0}/{folder.file_num || 0} 文件</span></TableCell>
                                            <TableCell>-</TableCell>
                                            <TableCell>-</TableCell>
                                            <TableCell>{folder.update_time?.replace('T', ' ') || "-"}</TableCell>
                                            <TableCell>
                                                <DropdownMenu>
                                                    <DropdownMenuTrigger asChild><Button size="icon" variant="ghost" className="size-8"><MoreHorizontal className="size-4" /></Button></DropdownMenuTrigger>
                                                    <DropdownMenuContent align="end" className={cn("w-36", forceLightClass)}>
                                                        <Button variant="ghost" className="w-full justify-start" onClick={() => setRenameFolder(folder)}><Edit className="mr-2 size-4" />重命名</Button>
                                                        <Button variant="ghost" className="w-full justify-start text-red-600" onClick={() => handleDeleteFolders([folder.full_path])}><Trash2 className="mr-2 size-4" />删除</Button>
                                                    </DropdownMenuContent>
                                                </DropdownMenu>
                                            </TableCell>
                                        </TableRow>
                                    ))}
                                    {files.map(file => (
                                        <TableRow key={file.id}>
                                            <TableCell><Checkbox checked={selectedFiles.includes(file.id)} onCheckedChange={() => toggleFile(file.id)} /></TableCell>
                                            <TableCell>
                                                <button className="flex min-w-0 items-center gap-2 text-left" onClick={() => setPreviewFileId(file.id)}>
                                                    <FileIcon type={file.suffix} className="size-5" />
                                                    <span className="truncate font-medium">{file.file_name}</span>
                                                </button>
                                            </TableCell>
                                            <TableCell><StatusIndicator status={file.status} remark={file.remark} /></TableCell>
                                            <TableCell>
                                                <FileTagBadges tags={file.tags} className="max-w-[360px]" />
                                            </TableCell>
                                            <TableCell>{formatFileSize(file.file_size)}</TableCell>
                                            <TableCell>{file.update_time?.replace('T', ' ') || "-"}</TableCell>
                                            <TableCell>
                                                <DropdownMenu>
                                                    <DropdownMenuTrigger asChild><Button size="icon" variant="ghost" className="size-8"><MoreHorizontal className="size-4" /></Button></DropdownMenuTrigger>
                                                    <DropdownMenuContent align="end" className={cn("w-36", forceLightClass)}>
                                                        <DropdownMenuItem onClick={() => openSingleTagDialog(file)} disabled={!writeable}>
                                                            <Tag className="mr-2 size-4" />打标签
                                                        </DropdownMenuItem>
                                                        <DropdownMenuItem className="text-red-600" onClick={() => handleDeleteFiles([file.id])} disabled={!writeable}>
                                                            <Trash2 className="mr-2 size-4" />删除
                                                        </DropdownMenuItem>
                                                    </DropdownMenuContent>
                                                </DropdownMenu>
                                            </TableCell>
                                        </TableRow>
                                    ))}
                                    {!folders.length && !files.length && (
                                        <TableRow>
                                            <TableCell colSpan={7} className="h-40 text-center text-muted-foreground">
                                                {isSearching ? "没有匹配的文件" : "当前目录为空"}
                                            </TableCell>
                                        </TableRow>
                                    )}
                                </TableBody>
                            </Table>
                        </div>
                    )}
                    {!dirLoading && selectedSpaceId && viewMode === "card" && (
                        <>
                        {!!currentPageItemCount && (
                            <div className="mb-3 flex items-center gap-2 text-sm">
                                <Checkbox
                                    checked={allCurrentPageSelected || (someCurrentPageSelected ? "indeterminate" : false)}
                                    onCheckedChange={toggleCurrentPageSelection}
                                />
                                <button className="text-muted-foreground hover:text-foreground" onClick={toggleCurrentPageSelection}>
                                    {allCurrentPageSelected ? "取消全选当前页" : "全选当前页"}
                                </button>
                            </div>
                        )}
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                            {folders.map(folder => (
                                <div key={folder.full_path} className="rounded-md border bg-background p-3">
                                    <div className="mb-3 flex items-start justify-between">
                                        <button className="flex min-w-0 items-center gap-2" onClick={() => enterPath(folder.full_path)}>
                                            <Folder className="size-6 text-amber-500" />
                                            <span className="truncate font-medium">{folder.name}</span>
                                        </button>
                                        <Checkbox checked={selectedFolders.includes(folder.full_path)} onCheckedChange={() => toggleFolder(folder.full_path)} />
                                    </div>
                                    <div className="text-sm text-muted-foreground">{folder.success_file_num || 0}/{folder.file_num || 0} 文件</div>
                                </div>
                            ))}
                            {files.map(file => (
                                <div key={file.id} className="rounded-md border bg-background p-3">
                                    <div className="mb-3 flex items-start justify-between">
                                        <button className="flex min-w-0 items-center gap-2" onClick={() => setPreviewFileId(file.id)}>
                                            <FileIcon type={file.suffix} className="size-6" />
                                            <span className="truncate font-medium">{file.file_name}</span>
                                        </button>
                                        <Checkbox checked={selectedFiles.includes(file.id)} onCheckedChange={() => toggleFile(file.id)} />
                                    </div>
                                    <StatusIndicator status={file.status} remark={file.remark} />
                                    <FileTagBadges tags={file.tags} className="mt-2 min-h-6" />
                                    <div className="mt-3 flex justify-end gap-1">
                                        <Button size="icon" variant="ghost" className="size-8" onClick={() => openSingleTagDialog(file)} disabled={!writeable}>
                                            <Tag className="size-4" />
                                        </Button>
                                        <Button size="icon" variant="ghost" className="size-8 text-red-600" onClick={() => handleDeleteFiles([file.id])} disabled={!writeable}>
                                            <Trash2 className="size-4" />
                                        </Button>
                                    </div>
                                    <div className="mt-3 text-xs text-muted-foreground">{file.update_time?.replace('T', ' ') || "-"}</div>
                                </div>
                            ))}
                            {!folders.length && !files.length && (
                                <div className="col-span-full flex h-40 items-center justify-center text-muted-foreground">
                                    {isSearching ? "没有匹配的文件" : "当前目录为空"}
                                </div>
                            )}
                        </div>
                        </>
                    )}
                </div>

                <div className="flex items-center justify-between border-t bg-background px-5 py-3 text-sm text-muted-foreground">
                    <span>当前位置：{currentPath || "根目录"}</span>
                    <AutoPagination page={page} pageSize={pageSize} total={total} onChange={setPage} className="m-0 w-auto justify-end" />
                </div>
            </main>

            <SimpleDialog open={spaceDialogOpen} title={config.createSpaceTitle} placeholder={config.spacePlaceholder} forceLight={isPersonalMode} onOpenChange={setSpaceDialogOpen} onConfirm={handleCreateSpace} />
            <KnowledgeSpaceSettingsDialog
                open={!!settingsSpace}
                space={settingsSpace}
                spaces={spaces}
                forceLight={isPersonalMode}
                onOpenChange={(open) => {
                    if (!open) setSettingsSpace(null);
                }}
                onSave={handleSaveSpaceSettings}
            />
            <SimpleDialog open={folderDialogOpen} title="新建目录" placeholder="目录名称" forceLight={isPersonalMode} onOpenChange={setFolderDialogOpen} onConfirm={handleCreateFolder} />
            <SimpleDialog open={!!renameFolder} title="重命名目录" placeholder="目录名称" initialValue={renameFolder?.name || ""} forceLight={isPersonalMode} onOpenChange={open => !open && setRenameFolder(null)} onConfirm={handleRenameFolder} />
            <SimpleDialog open={moveOpen} title="移动到目录" placeholder="目标目录，留空表示根目录" initialValue={moveTargetPath} forceLight={isPersonalMode} onOpenChange={setMoveOpen} onConfirm={value => handleMove(value)} />
            <KnowledgeTagDialog
                open={tagDialogOpen}
                tags={tags}
                title={tagDialogMode === "single" ? "编辑文件标签" : "批量打标签"}
                initialTagIds={tagDialogInitialTagIds}
                forceLight={isPersonalMode}
                onOpenChange={(open) => {
                    setTagDialogOpen(open);
                    if (!open) setCurrentTagFile(null);
                }}
                onSave={handleSaveTags}
            />
        </div>
    );
}
