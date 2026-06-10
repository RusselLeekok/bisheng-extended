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
    batchDownloadKnowledgeFilesApi,
    copyLibDatabase,
    createFileLib,
    createKnowledgeFolderApi,
    createKnowledgeTagApi,
    deleteFile,
    deleteFileLib,
    deleteKnowledgeFolderApi,
    downloadKnowledgeFileApi,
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
import { cn, downloadBlob } from "@/util/utils";
import {
    ChevronDown,
    ChevronRight,
    CircleAlert,
    Copy,
    Download,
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
import { useTranslation } from "react-i18next";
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
    confirmText,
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
    const { t } = useTranslation("knowledge");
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
                    <Button variant="outline" onClick={() => onOpenChange(false)}>{t("cancel")}</Button>
                    <Button onClick={() => onConfirm(value.trim())}>{confirmText || t("confirm")}</Button>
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
    const { t } = useTranslation("knowledge");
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
                message({ variant: "error", description: t("loadModelConfigFailed") });
            });
        }
    }, [message, open, space, t]);

    useEffect(() => {
        if (open) return;
        setSubmitting(false);
        setModelChanged(false);
    }, [open]);

    const handleSubmit = async () => {
        if (!space) return;
        const nextName = name.trim();
        const nextDescription = description.trim();

        if (!nextName) return message({ variant: "error", description: t("inputSpaceName") });
        if (nextName.length > 200) return message({ variant: "error", description: t("spaceNameLengthLimit") });
        if (nextDescription.length > 200) return message({ variant: "error", description: t("descLengthLimit") });
        if (!modelId) return message({ variant: "error", description: t("embeddingModelRequired") });
        if (spaces.some(item => item.id !== space.id && item.name === nextName)) {
            return message({ variant: "error", description: t("spaceNameExists") });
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
                    <DialogTitle>{t("knowledgeBaseSettings")}</DialogTitle>
                    <DialogDescription className="sr-only">{t("settingsDescription")}</DialogDescription>
                </DialogHeader>
                <div className="flex flex-col gap-4 py-2">
                    {space && (
                        <div className="space-y-4">
                            <div className="grid grid-cols-[220px_1fr] items-center gap-6">
                                <label className="bisheng-label text-sm text-gray-500">{t("knowledgeBaseId")}</label>
                                <div className="text-sm">{space.id}</div>
                            </div>
                            <div className="grid grid-cols-[220px_1fr] items-center gap-6">
                                <label className="bisheng-label text-sm text-gray-500">{t("creationTime")}</label>
                                <div className="text-sm">{space.create_time ? space.create_time.replace("T", " ") : "-"}</div>
                            </div>
                        </div>
                    )}
                    <div>
                        <label htmlFor="workspace-knowledge-name" className="bisheng-label">{t("knowledgeBaseName")}</label>
                        <span className="text-red-500">*</span>
                        <Input
                            id="workspace-knowledge-name"
                            value={name}
                            maxLength={200}
                            placeholder={t("inputSpaceName")}
                            onChange={event => setName(event.target.value)}
                        />
                    </div>
                    <div>
                        <label htmlFor="workspace-knowledge-desc" className="bisheng-label">{t("knowledgeBaseDesc")}</label>
                        <Textarea
                            id="workspace-knowledge-desc"
                            value={description}
                            rows={8}
                            maxLength={200}
                            placeholder={t("pleaseEnterDesc")}
                            onChange={event => setDescription(event.target.value)}
                        />
                    </div>
                    <div>
                        <label htmlFor="workspace-knowledge-model" className="bisheng-label">{t("embeddingModelSelection")}</label>
                        {isLoading ? (
                            <div className="flex items-center gap-2 rounded-md border bg-gray-50 p-3">
                                <LoadIcon className="size-4 animate-spin" />
                                <span className="text-sm text-gray-600">{t("loadingModels")}</span>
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
                            <div className="rounded-md border bg-gray-50 p-3 text-sm text-gray-600">{t("noModelsAvailable")}</div>
                        )}
                        {modelChanged && (
                            <p className="mt-1 flex items-center gap-1 text-sm text-red-500">
                                <CircleAlert className="size-4" />
                                {t("embeddingModelWarning")}
                            </p>
                        )}
                    </div>
                </div>
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>{t("cancel")}</Button>
                    <Button onClick={handleSubmit} disabled={submitting}>
                        {submitting && <LoadIcon className="mr-1 size-4 animate-spin" />}
                        {t("confirm")}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

function KnowledgeTagDialog({
    open,
    tags,
    title,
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
    onSave: (selectedTagIds: number[], newTagName: string) => void;
}) {
    const { t } = useTranslation("knowledge");
    const displayTitle = title || t("tagging");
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
                    <DialogTitle>{displayTitle}</DialogTitle>
                    <DialogDescription className="sr-only">{t("tagDialogDesc")}</DialogDescription>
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
                        {!tags.length && <span className="text-sm text-muted-foreground">{t("noTags")}</span>}
                    </div>
                    <Input value={newName} maxLength={32} placeholder={t("newTag")} onChange={e => setNewName(e.target.value)} />
                </div>
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>{t("cancel")}</Button>
                    <Button onClick={() => onSave(selected, newName.trim())}>{t("save")}</Button>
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
    const { t } = useTranslation("knowledge");
    const navigate = useNavigate();
    const { id } = useParams();
    const [searchParams] = useSearchParams();
    const currentPath = searchParams.get("path") || "";
    const { message } = useToast();
    const config = WORKSPACE_CONFIG[mode];
    const isPersonalMode = mode === "personal";
    const forceLightClass = isPersonalMode ? "knowledge-workspace-force-light" : "";

    const statusOptions = useMemo(() => [
        { value: 2, label: t("completed") },
        { value: 1, label: t("parsing") },
        { value: 3, label: t("parseFailed") },
        { value: 6, label: t("timeout") },
    ], [t]);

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

    const loadSpaces = useCallback((ignoreRouteId = false) => {
        setSpacesLoading(true);
        captureAndAlertRequestErrorHoc(
            readFileLibDatabase({ page: 1, pageSize: 100, name: "", type: config.knowledgeType })
                .then(res => {
                    const list = res.data || [];
                    setSpaces(list);
                    const routeSpaceId = !ignoreRouteId && id ? Number(id) : undefined;
                    const routeSpace = routeSpaceId ? list.find(space => space.id === routeSpaceId) : undefined;

                    if (routeSpace) {
                        setSelectedSpaceId(routeSpace.id);
                        return;
                    }

                    if (list.length) {
                        setSelectedSpaceId(list[0].id);
                        navigate(`${config.routeBase}/${list[0].id}`, { replace: true });
                        return;
                    }

                    setSelectedSpaceId(undefined);
                    if (routeSpaceId) {
                        navigate(config.routeBase, { replace: true });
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
        if (!name) return message({ variant: "error", description: t("inputSpaceNameRequired", { placeholder: t(`${mode}.spacePlaceholder`) }) });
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
        const rawBase = t("copyOf", { name: space.name }).slice(0, 196);
        if (!spaces.some(item => item.name === rawBase)) return rawBase;

        for (let index = 2; index < 1000; index += 1) {
            const suffix = ` ${index}`;
            const nextName = `${rawBase.slice(0, 200 - suffix.length)}${suffix}`;
            if (!spaces.some(item => item.name === nextName)) return nextName;
        }

        return `${t("copyOf", { name: space.name.slice(0, 180) })} ${Date.now().toString().slice(-8)}`;
    };

    const handleCopySpace = async (space: KnowledgeSpace) => {
        const nextName = getCopyName(space);
        await captureAndAlertRequestErrorHoc(
            copyLibDatabase(space.id, nextName).then(() => {
                message({ variant: "success", description: t("copySuccess") });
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
                message({ variant: "success", description: t("saveSuccess") });
                loadSpaces();
                if (settingsSpace.id === selectedSpaceId) loadDirectory();
            })
        );
    };

    const handleDeleteSpace = (space: KnowledgeSpace) => {
        bsConfirm({
            title: t("deleteSpaceTitle"),
            desc: t("deleteSpaceConfirm", { name: space.name }),
            onOk(next) {
                captureAndAlertRequestErrorHoc(deleteFileLib(space.id).then(() => {
                    setSelectedSpaceId(undefined);
                    setFolders([]);
                    setFiles([]);
                    setTotal(0);
                    setSelectedFiles([]);
                    setSelectedFolders([]);
                    navigate(config.routeBase, { replace: true });
                    loadSpaces(true);
                })).finally(next);
            },
        });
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

    const handleDeleteFolders = (paths: string[]) => {
        if (!selectedSpaceId || !paths.length) return;
        bsConfirm({
            title: t("deleteFolderTitle"),
            desc: t("deleteFolderConfirm"),
            onOk(next) {
                captureAndAlertRequestErrorHoc((async () => {
                    for (const path of paths) {
                        await deleteKnowledgeFolderApi(selectedSpaceId, path);
                    }
                    reloadAfterMutation();
                })()).finally(next);
            },
        });
    };

    const handleDeleteFiles = (fileIds: number[]) => {
        if (!fileIds.length) return;
        bsConfirm({
            title: t("deleteFileTitle"),
            desc: t("deleteFileConfirm", { count: fileIds.length }),
            onOk(next) {
                captureAndAlertRequestErrorHoc(Promise.all(fileIds.map(fileId => deleteFile(fileId))).then(() => {
                    reloadAfterMutation();
                })).finally(next);
            },
        });
    };

    const handleBatchDelete = () => {
        if (!selectedFiles.length && !selectedFolders.length) return;
        bsConfirm({
            title: t("deleteSelectedTitle"),
            desc: t("deleteSelectedConfirm"),
            onOk(next) {
                captureAndAlertRequestErrorHoc((async () => {
                    await Promise.all(selectedFiles.map(fileId => deleteFile(fileId)));
                    if (selectedSpaceId) {
                        for (const path of selectedFolders) {
                            await deleteKnowledgeFolderApi(selectedSpaceId, path);
                        }
                    }
                    reloadAfterMutation();
                })()).finally(next);
            },
        });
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
                if ((!selectedFiles.length && !selectedFolders.length) || !nextTagIds.length) return;
                await batchAddKnowledgeFileTagsApi(selectedSpaceId, selectedFiles, nextTagIds, selectedFolders);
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

    const handleDownload = async (file: KnowledgeFileItem) => {
        await captureAndAlertRequestErrorHoc(
            downloadKnowledgeFileApi(file.id).then(blob => {
                downloadBlob(blob, file.file_name || `knowledge-file-${file.id}`);
            })
        );
    };

    const handleBatchDownload = async () => {
        if (!selectedSpaceId || (!selectedFiles.length && !selectedFolders.length)) return;
        await captureAndAlertRequestErrorHoc(
            batchDownloadKnowledgeFilesApi(selectedSpaceId, selectedFiles, selectedFolders).then(blob => {
                const timestamp = new Date()
                    .toISOString()
                    .replace(/[-:]/g, "")
                    .replace(/\..+/, "")
                    .replace("T", "_");
                downloadBlob(blob, `${selectedSpace?.name || "knowledge"}_${timestamp}.zip`);
            })
        );
    };

    const uploadUrl = selectedSpaceId
        ? `${config.uploadBase}/${selectedSpaceId}${currentPath ? `?path=${encodeURIComponent(currentPath)}` : ""}`
        : config.routeBase;

    const handleShare = async () => {
        try {
            await navigator.clipboard.writeText(window.location.href);
            message({ variant: "success", description: t("linkCopied") });
        } catch {
            message({ variant: "error", description: t("copyLinkFailed") });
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
                                    {t("docKnowledge")}
                                </Button>
                                <Button
                                    size="sm"
                                    variant="ghost"
                                    className="h-8 px-3 text-primary-foreground hover:bg-primary/90 hover:text-primary-foreground"
                                    onClick={() => navigate("/filelib/qalib")}
                                >
                                    {t("qaKnowledge")}
                                </Button>
                            </div>
                        ) : (
                            <div className="font-semibold">{t(`${mode}.spaceTitle`)}</div>
                        )}
                        <Button size="sm" variant="outline" onClick={() => setSpaceDialogOpen(true)}>
                            <Plus className="mr-1 size-4" />{t("create")}
                        </Button>
                    </div>
                </div>
                <div className="flex-1 overflow-y-auto p-2">
                    <div className="px-3 pb-2 pt-1 text-xs text-muted-foreground">{t("createdByMe")}</div>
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
                                        <Copy className="mr-2 size-4" />{t("copy")}
                                    </DropdownMenuItem>
                                    <DropdownMenuItem onClick={() => setSettingsSpace(space)}>
                                        <Settings className="mr-2 size-4" />{t("settings")}
                                    </DropdownMenuItem>
                                    <DropdownMenuItem className="text-red-600" onClick={() => handleDeleteSpace(space)}>
                                        <Trash2 className="mr-2 size-4" />{t("delete")}
                                    </DropdownMenuItem>
                                </DropdownMenuContent>
                            </DropdownMenu>
                        </div>
                    ))}
                    {!spacesLoading && !spaces.length && (
                        <div className="px-3 py-8 text-center text-sm text-muted-foreground">{t(`${mode}.emptyText`)}</div>
                    )}
                </div>
            </aside>

            <main className="flex min-w-0 flex-1 flex-col">
                <div className="border-b bg-background px-5 py-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="flex min-w-0 items-center gap-1 text-sm">
                            <button className="font-medium text-primary" onClick={() => enterPath("")}>{selectedSpace?.name || t(`${mode}.fallbackName`)}</button>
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
                                <Share2 className="mr-1 size-4" />{t("share")}
                            </Button>
                        </div>
                    </div>
                    <div className="mt-4 flex items-center gap-2">
                        <div className="relative min-w-[260px] flex-1">
                            <SearchInput
                                value={keyword}
                                placeholder={t("searchFileName")}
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
                                        {t("tag")}
                                        <ChevronDown className="size-3" />
                                    </Button>
                                </DropdownMenuTrigger>
                                <DropdownMenuContent align="end" sideOffset={8} className={cn("w-64 rounded-lg p-2 shadow-lg", forceLightClass)}>
                                    <div className="pb-2">
                                        <Input
                                            value={tagKeyword}
                                            placeholder={t("metadatainfor.searchMetadata")}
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
                                        )) : <div className="rounded-md px-3 py-6 text-center text-sm text-muted-foreground">{tags.length ? t("noMatchingTags") : t("noTags")}</div>}
                                    </div>
                                    {!!tagFilters.length && (
                                        <>
                                            <DropdownMenuSeparator className="my-2" />
                                            <DropdownMenuItem className="h-9 rounded-md text-sm text-muted-foreground" onClick={() => { setTagFilters([]); setPage(1); }}>
                                                {t("clearTagFilter")}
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
                                <DropdownMenuLabel className="px-2 pb-2 pt-1 text-xs font-medium text-muted-foreground">{t("parseStatus")}</DropdownMenuLabel>
                                {statusOptions.map(option => (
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
                                                {t("clearStatusFilter")}
                                            </DropdownMenuItem>
                                    </>
                                )}
                            </DropdownMenuContent>
                        </DropdownMenu>
                        <DropdownMenu>
                            <DropdownMenuTrigger asChild>
                                <Button disabled={!writeable || !selectedSpaceId}>
                                    <Plus className="mr-1 size-4" />{t("addNew")}
                                </Button>
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" className={cn("w-36", forceLightClass)}>
                                <DropdownMenuItem onClick={() => setFolderDialogOpen(true)}>
                                    <FolderPlus className="mr-2 size-4" />{t("newFolder")}
                                </DropdownMenuItem>
                                <DropdownMenuItem onClick={() => navigate(uploadUrl)}>
                                    <Upload className="mr-2 size-4" />{t("uploadFile")}
                                </DropdownMenuItem>
                            </DropdownMenuContent>
                        </DropdownMenu>
                    </div>
                    {isSearching && (
                        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
                            {!!keyword.trim() && <Badge>{t("keywordLabel")}{keyword}</Badge>}
                            {statusFilters.map(status => <Badge key={status}>{t("statusLabel")}{statusOptions.find(item => item.value === status)?.label || status}</Badge>)}
                            {tagFilters.map(tagId => <Badge key={tagId}>{t("tagLabel")}{tags.find(item => item.id === tagId)?.name || tagId}</Badge>)}
                            <Button variant="ghost" size="sm" onClick={() => { setKeyword(""); setStatusFilters([]); setTagFilters([]); setPage(1); }}>
                                <X className="mr-1 size-4" />{t("clear")}
                            </Button>
                        </div>
                    )}
                    {!!selectedCount && (
                        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-md bg-primary/5 px-3 py-2 text-sm">
                            <span>{t("selectedItemsFormat", { files: selectedFiles.length, folders: selectedFolders.length })}</span>
                            <Button size="sm" variant="outline" onClick={handleBatchDownload} disabled={!selectedSpaceId}><Download className="mr-1 size-4" />{t("download")}</Button>
                            <Button size="sm" variant="outline" onClick={() => { setMoveTargetPath(""); setMoveOpen(true); }} disabled={!writeable}><Move className="mr-1 size-4" />{t("move")}</Button>
                            <Button size="sm" variant="outline" onClick={openBatchTagDialog} disabled={!writeable || !selectedFiles.length}><Tag className="mr-1 size-4" />{t("tagging")}</Button>
                            <Button size="sm" variant="outline" onClick={handleRetry} disabled={!writeable || !selectedFiles.length}><RotateCw className="mr-1 size-4" />{t("retry")}</Button>
                            <Button size="sm" variant="outline" className="text-red-600" onClick={handleBatchDelete} disabled={!writeable}><Trash2 className="mr-1 size-4" />{t("delete")}</Button>
                            <Button size="sm" variant="ghost" onClick={clearSelection}>{t("cancelSelection")}</Button>
                        </div>
                    )}
                </div>

                <div className="min-h-0 flex-1 overflow-y-auto p-5">
                    {dirLoading && <div className="flex h-56 items-center justify-center"><LoadingIcon /></div>}
                    {!dirLoading && !selectedSpaceId && (
                        <div className="flex h-56 flex-col items-center justify-center gap-3 text-muted-foreground">
                            <Folder className="size-10" />
                            <span>{t(`${mode}.emptyText`)}</span>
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
                                        <TableHead>{t("name")}</TableHead>
                                        <TableHead>{t("status")}</TableHead>
                                        <TableHead>{t("tag")}</TableHead>
                                        <TableHead>{t("size")}</TableHead>
                                        <TableHead>{t("updateTime")}</TableHead>
                                        <TableHead className="w-[132px] text-right">{t("operations")}</TableHead>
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
                                            <TableCell><span className="text-sm text-muted-foreground">{t("filesCountFormat", { success: folder.success_file_num || 0, total: folder.file_num || 0 })}</span></TableCell>
                                            <TableCell>-</TableCell>
                                            <TableCell>-</TableCell>
                                            <TableCell>{folder.update_time?.replace('T', ' ') || "-"}</TableCell>
                                            <TableCell className="text-right">
                                                <DropdownMenu>
                                                    <DropdownMenuTrigger asChild><Button size="icon" variant="ghost" className="size-8"><MoreHorizontal className="size-4" /></Button></DropdownMenuTrigger>
                                                    <DropdownMenuContent align="end" className={cn("w-36", forceLightClass)}>
                                                        <DropdownMenuItem onClick={() => setRenameFolder(folder)}>
                                                            <Edit className="mr-2 size-4" />{t("rename")}
                                                        </DropdownMenuItem>
                                                        <DropdownMenuItem className="text-red-600" onClick={() => handleDeleteFolders([folder.full_path])}>
                                                            <Trash2 className="mr-2 size-4" />{t("delete")}
                                                        </DropdownMenuItem>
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
                                            <TableCell className="text-right">
                                                <div className="flex items-center justify-end gap-1">
                                                    <Button size="icon" variant="ghost" className="size-8" onClick={() => handleDownload(file)}>
                                                        <Download className="size-4" />
                                                    </Button>
                                                    <Button size="icon" variant="ghost" className="size-8" onClick={() => openSingleTagDialog(file)} disabled={!writeable}>
                                                        <Tag className="size-4" />
                                                    </Button>
                                                    <Button size="icon" variant="ghost" className="size-8 text-red-600" onClick={() => handleDeleteFiles([file.id])} disabled={!writeable}>
                                                        <Trash2 className="size-4" />
                                                    </Button>
                                                </div>
                                            </TableCell>
                                        </TableRow>
                                    ))}
                                    {!folders.length && !files.length && (
                                        <TableRow>
                                            <TableCell colSpan={7} className="h-40 text-center text-muted-foreground">
                                                {isSearching ? t("file.noSearchResults") : t("emptyFolder")}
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
                                    {allCurrentPageSelected ? t("deselectPage") : t("selectPage")}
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
                                    <div className="text-sm text-muted-foreground">{t("filesCountFormat", { success: folder.success_file_num || 0, total: folder.file_num || 0 })}</div>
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
                                        <Button size="icon" variant="ghost" className="size-8" onClick={() => handleDownload(file)}>
                                            <Download className="size-4" />
                                        </Button>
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
                                    {isSearching ? t("file.noSearchResults") : t("emptyFolder")}
                                </div>
                            )}
                        </div>
                        </>
                    )}
                </div>

                <div className="flex items-center justify-between border-t bg-background px-5 py-3 text-sm text-muted-foreground">
                    <span>{t("currentLocation")}{currentPath || t("rootFolder")}</span>
                    <AutoPagination page={page} pageSize={pageSize} total={total} onChange={setPage} className="m-0 w-auto justify-end" />
                </div>
            </main>

            <SimpleDialog open={spaceDialogOpen} title={t(`${mode}.createSpaceTitle`)} placeholder={t(`${mode}.spacePlaceholder`)} forceLight={isPersonalMode} onOpenChange={setSpaceDialogOpen} onConfirm={handleCreateSpace} />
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
            <SimpleDialog open={folderDialogOpen} title={t("newFolder")} placeholder={t("folderName")} forceLight={isPersonalMode} onOpenChange={setFolderDialogOpen} onConfirm={handleCreateFolder} />
            <SimpleDialog open={!!renameFolder} title={t("renameFolder")} placeholder={t("folderName")} initialValue={renameFolder?.name || ""} forceLight={isPersonalMode} onOpenChange={open => !open && setRenameFolder(null)} onConfirm={handleRenameFolder} />
            <SimpleDialog open={moveOpen} title={t("moveToFolder")} placeholder={t("targetFolderPlaceholder")} initialValue={moveTargetPath} forceLight={isPersonalMode} onOpenChange={setMoveOpen} onConfirm={value => handleMove(value)} />
            <KnowledgeTagDialog
                open={tagDialogOpen}
                tags={tags}
                title={tagDialogMode === "single" ? t("editFileTag") : t("batchTagging")}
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
