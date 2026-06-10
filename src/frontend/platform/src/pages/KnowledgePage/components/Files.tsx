import { Link, useNavigate, useParams } from "react-router-dom";
import { Button } from "../../../components/bs-ui/button";
import { Badge } from "../../../components/bs-ui/badge";
import {
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow
} from "../../../components/bs-ui/table";

import { FileIcon } from "@/components/bs-icons/file";
import { LoadingIcon } from "@/components/bs-icons/loading";
import { bsConfirm } from "@/components/bs-ui/alertDialog/useConfirm";
import { Checkbox } from "@/components/bs-ui/checkBox";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/bs-ui/dialog";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/bs-ui/tooltip";
import Tip from "@/components/bs-ui/tooltip/tip";
import { downloadBlob, truncateString } from "@/util/utils";
import { DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from "@/components/bs-ui/dropdownMenu";
import { ChevronDown, CircleAlertIcon, ClipboardPenLine, Download, Filter, RotateCw, Tag, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Input, SearchInput } from "../../../components/bs-ui/input";
import AutoPagination from "../../../components/bs-ui/pagination/autoPagination";
import {
    batchAddKnowledgeFileTagsApi,
    createKnowledgeTagApi,
    deleteFile,
    downloadKnowledgeFileApi,
    getKnowledgeDetailApi,
    getKnowledgeTagsApi,
    readFileByLibDatabase,
    retryKnowledgeFileApi,
    updateKnowledgeFileTagsApi
} from "../../../controllers/API";
import { captureAndAlertRequestErrorHoc } from "../../../controllers/request";
import { useTable } from "../../../util/hook";
import useKnowledgeStore from "../useKnowledgeStore";
import { MetadataManagementDialog } from "./MetadataManagementDialog";

interface StatusIndicatorProps {
    status: number;
    remark?: string;
}
// 1. 定义状态配置映射表
const STATUS_CONFIG: Record<number, { labelKey: string; colorClass: string; bgClass: string }> = {
    1: { labelKey: "parsing", colorClass: "text-[#4D9BF0]", bgClass: "bg-[#4D9BF0]" },
    2: { labelKey: "completed", colorClass: "text-green-500", bgClass: "bg-green-500" },
    3: { labelKey: "parseFailed", colorClass: "text-red-500", bgClass: "bg-red-500" },
    4: { labelKey: "parsing", colorClass: "text-[#4D9BF0]", bgClass: "bg-[#4D9BF0]" },
    5: { labelKey: "queuing", colorClass: "text-yellow-500", bgClass: "bg-yellow-500" },
    6: { labelKey: "timeout", colorClass: "text-red-500", bgClass: "bg-red-500" },
};

export const StatusIndicator: React.FC<StatusIndicatorProps> = ({ status, remark }) => {
    const { t } = useTranslation('knowledge')
    const config = STATUS_CONFIG[status];
    const reason = useMemo(() => {
        if (remark?.indexOf('{') === 0) {
            try {
                const obj = JSON.parse(remark)
                return t(`errors.${obj.status_code}`, obj.data)
            } catch (error) {
                return remark
            }
        }
        return remark
    }, [remark, t])

    // 如果状态不在定义中，返回 null 或默认 UI
    if (!config) return null;

    const renderTooltip = () => {
        let tooltipContent = "";

        if (status === 3 && remark) {
            tooltipContent = reason; // 解析失败的报错原因
        } else if (status === 6) {
            tooltipContent = t('timeoutTip', { ns: 'knowledge' })
        }

        if (!tooltipContent) return null;

        return (
            <TooltipProvider delayDuration={100}>
                <Tooltip>
                    <TooltipTrigger asChild>
                        <CircleAlertIcon size={16} className="cursor-pointer" />
                    </TooltipTrigger>
                    <TooltipContent side="top" className="whitespace-pre-line">
                        <div className="max-w-96 text-left break-all whitespace-normal">
                            {tooltipContent}
                        </div>
                    </TooltipContent>
                </Tooltip>
            </TooltipProvider>
        );
    };

    const BadgeContent = (
        <div className="flex items-center gap-2 cursor-default">
            <span className={`size-[6px] rounded-full ${config?.bgClass}`}></span>
            <span className={`font-[500] text-[14px] leading-[100%] text-center flex gap-0.5 items-center ${config?.colorClass}`}>
                {t(config?.labelKey, { ns: 'knowledge' })}
                {(status === 3 || status === 6) && renderTooltip()}
            </span>
        </div>
    );

    // 其他状态直接渲染内容
    return BadgeContent;
};

interface KnowledgeTag {
    id: number;
    name: string;
    scope?: string;
}

const formatFileSize = (size?: number) => {
    if (size === undefined || size === null) return "-";
    if (size < 1024) return `${size}B`;
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(2)}KB`;
    return `${(size / 1024 / 1024).toFixed(2)}MB`;
};

function FileTagDialog({
    open,
    onOpenChange,
    tags,
    initialTagIds = [],
    title,
    onSave,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    tags: KnowledgeTag[];
    initialTagIds?: number[];
    title: string;
    onSave: (tagIds: number[], newTagName: string) => void;
}) {
    const { t } = useTranslation("knowledge");
    const [selectedTagIds, setSelectedTagIds] = useState<number[]>([]);
    const [newTagName, setNewTagName] = useState("");

    useEffect(() => {
        if (open) {
            setSelectedTagIds(initialTagIds);
            setNewTagName("");
        }
    }, [open, initialTagIds]);

    const toggleTag = (tagId: number) => {
        setSelectedTagIds(prev =>
            prev.includes(tagId) ? prev.filter(id => id !== tagId) : [...prev, tagId]
        );
    };

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-[520px]">
                <DialogHeader>
                    <DialogTitle>{title}</DialogTitle>
                </DialogHeader>
                <div className="space-y-4">
                    <div className="flex flex-wrap gap-2 max-h-56 overflow-y-auto">
                        {tags.map(tag => (
                            <button
                                key={tag.id}
                                type="button"
                                onClick={() => toggleTag(tag.id)}
                                className={`rounded-md border px-2 py-1 text-sm ${selectedTagIds.includes(tag.id)
                                    ? "border-primary bg-primary text-primary-foreground"
                                    : "border-input bg-background"
                                    }`}
                            >
                                {tag.name}
                            </button>
                        ))}
                        {tags.length === 0 && <span className="text-sm text-muted-foreground">{t("noTags")}</span>}
                    </div>
                    <Input
                        value={newTagName}
                        onChange={(e) => setNewTagName(e.target.value)}
                        placeholder={t("newTag")}
                        maxLength={32}
                    />
                </div>
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>{t("cancel")}</Button>
                    <Button onClick={() => onSave(selectedTagIds, newTagName)}>{t("save")}</Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export default function Files({ onPreview, personalMode = false }) {
    const { t } = useTranslation('knowledge')
    const { id } = useParams()

    const { isEditable, setEditable } = useKnowledgeStore();
    const { page, pageSize, data: datalist, total, loading, setPage, search, reload, filterData } = useTable({ cancelLoadingWhenReload: true }, (param) =>
        readFileByLibDatabase({ ...param, id, name: param.keyword }).then(res => {
            setEditable(res.writeable)
            return res
        })
    )
    const [metadataOpen, setMetadataOpen] = useState(false);
    const navigate = useNavigate()

    // Store complete file objects (preserving all original parameters)
    const [selectedFileObjs, setSelectedFileObjs] = useState<Array<Record<string, any>>>([]);
    const [isAllSelected, setIsAllSelected] = useState(false);

    const [selectedFilters, setSelectedFilters] = useState<number[]>([]);
    const [tempFilters, setTempFilters] = useState<number[]>([]);
    const [isFilterOpen, setIsFilterOpen] = useState(false);
    const [knowledgeTags, setKnowledgeTags] = useState<KnowledgeTag[]>([]);
    const [selectedTagFilters, setSelectedTagFilters] = useState<number[]>([]);
    const [tempTagFilters, setTempTagFilters] = useState<number[]>([]);
    const [isTagFilterOpen, setIsTagFilterOpen] = useState(false);
    const [tagDialogOpen, setTagDialogOpen] = useState(false);
    const [tagDialogMode, setTagDialogMode] = useState<"single" | "batch">("single");
    const [currentTagFile, setCurrentTagFile] = useState<Record<string, any> | null>(null);
    const [metadataFields, setMetadataFields] = useState<Array<{ field_name: string; field_type: string }>>([]);
    // Polling during parsing
    const timerRef = useRef(null)
    useEffect(() => {
        if (datalist.some(el => el.status === 1)) {
            timerRef.current = setTimeout(() => {
                reload()
            }, 5000)
            return () => clearTimeout(timerRef.current)
        }
    }, [datalist])

    const applyFilters = () => {
        setSelectedFilters([...tempFilters]);
        const params: any = {};
        if (tempFilters.length > 0) {
            params.status = tempFilters;
        } else {
            params.status = [];
        }
        params.tag_ids = selectedTagFilters;

        filterData(params);
        setIsFilterOpen(false);
        setSelectedFileObjs([]);
        setIsAllSelected(false);
    };

    const resetFilters = () => {
        const emptyFilters: number[] = [];
        setTempFilters(emptyFilters);
        setSelectedFilters(emptyFilters);
        filterData({ status: [], tag_ids: selectedTagFilters });
        setIsFilterOpen(false);
        setSelectedFileObjs([]);
        setIsAllSelected(false);
    };

    const loadTags = () => {
        if (!id) return;
        getKnowledgeTagsApi(id).then((res: any) => {
            setKnowledgeTags(res?.data || res || []);
        }).catch(() => {
            setKnowledgeTags([]);
        });
    };

    const applyTagFilters = () => {
        setSelectedTagFilters([...tempTagFilters]);
        filterData({
            status: selectedFilters,
            tag_ids: tempTagFilters,
        });
        setIsTagFilterOpen(false);
        setSelectedFileObjs([]);
        setIsAllSelected(false);
    };

    const resetTagFilters = () => {
        setTempTagFilters([]);
        setSelectedTagFilters([]);
        filterData({ status: selectedFilters, tag_ids: [] });
        setIsTagFilterOpen(false);
        setSelectedFileObjs([]);
        setIsAllSelected(false);
    };

    const toggleTagFilter = (tagId: number) => {
        const nextTagFilters = selectedTagFilters.includes(tagId)
            ? selectedTagFilters.filter(id => id !== tagId)
            : [...selectedTagFilters, tagId];
        setSelectedTagFilters(nextTagFilters);
        setTempTagFilters(nextTagFilters);
        filterData({ status: selectedFilters, tag_ids: nextTagFilters });
        setSelectedFileObjs([]);
        setIsAllSelected(false);
    };

    const handleDelete = (id) => {
        bsConfirm({
            title: t('prompt'),
            desc: t('confirmDeleteFile'),
            onOk(next) {
                captureAndAlertRequestErrorHoc(deleteFile(id).then(res => {
                    reload()
                    setSelectedFileObjs(prev => prev.filter(file => file.id !== id));
                }))
                next()
            },
        })
    }

    // Retry parsing (preserving original file parameter structure)
    const handleRetry = (files) => {
        captureAndAlertRequestErrorHoc(retryKnowledgeFileApi({ file_objs: files }).then(res => {
            reload()
        }))
    }

    const handleDownload = (file: Record<string, any>) => {
        captureAndAlertRequestErrorHoc(
            downloadKnowledgeFileApi(file.id).then((blob) => {
                downloadBlob(blob, file.file_name || `knowledge-file-${file.id}`);
            })
        );
    };

    // Select all/Deselect all (storing complete file objects)
    const toggleSelectAll = (checked: boolean) => {
        if (checked) {
            // Select all current page and deduplicate
            const newFiles = datalist
                .filter(file => !selectedFileObjs.some(item => item.id === file.id))
                .map(file => ({ ...file })); // Deep copy to preserve all parameters
            setSelectedFileObjs([...selectedFileObjs, ...newFiles]);
        } else {
            // Deselect all current page
            const currentPageIds = new Set(datalist.map(file => file.id));
            setSelectedFileObjs(prev => prev.filter(file => !currentPageIds.has(file.id)));
        }
        setIsAllSelected(checked);
    };

    // Single file selection/deselection
    const toggleSelectFile = (file: Record<string, any>, checked: boolean) => {
        if (checked) {
            // Avoid duplicate additions
            if (!selectedFileObjs.some(item => item.id === file.id)) {
                setSelectedFileObjs([...selectedFileObjs, { ...file }]);
            }
        } else {
            setSelectedFileObjs(prev => prev.filter(item => item.id !== file.id));
            setIsAllSelected(false);
        }
    };

    // Check if current page is fully selected
    const isCurrentPageAllSelected = useMemo(() => {
        if (datalist.length === 0) return false;
        const selectedIds = new Set(selectedFileObjs.map(file => file.id));
        return datalist.every(file => selectedIds.has(file.id));
    }, [datalist, selectedFileObjs]);

    // Batch delete
    const handleBatchDelete = () => {
        bsConfirm({
            title: t('prompt'),
            desc: t('confirmDeleteSelectedFiles', { count: selectedFileObjs.length }),
            onOk(next) {
                captureAndAlertRequestErrorHoc(Promise.all(
                    selectedFileObjs.map(file => deleteFile(file.id))
                ).then(() => {
                    setPage(1);
                    reload();
                    setSelectedFileObjs([]);
                    setIsAllSelected(false);
                }))
                next();
            },
        })
    }

    // Batch retry
    const handleBatchRetry = () => {
        // Filter failed files, preserving complete parameters
        const failedFiles = selectedFileObjs.filter(file => file.status === 3);

        if (failedFiles.length > 0) {
            handleRetry(failedFiles); // Directly pass complete file object array
            setSelectedFileObjs([]);
            setIsAllSelected(false);
        }
    }

    const openSingleTagDialog = (file: Record<string, any>) => {
        setTagDialogMode("single");
        setCurrentTagFile(file);
        setTagDialogOpen(true);
    };

    const openBatchTagDialog = () => {
        setTagDialogMode("batch");
        setCurrentTagFile(null);
        setTagDialogOpen(true);
    };

    const handleSaveTags = async (tagIds: number[], newTagName: string) => {
        const nextTagIds = [...tagIds];
        const normalizedName = newTagName.trim();
        if (normalizedName) {
            const existed = knowledgeTags.find(tag => tag.name === normalizedName);
            if (existed) {
                if (!nextTagIds.includes(existed.id)) nextTagIds.push(existed.id);
            } else {
                const created: any = await createKnowledgeTagApi(id, normalizedName);
                const newTag = created?.data || created;
                if (newTag?.id) {
                    nextTagIds.push(newTag.id);
                }
            }
        }
        if (tagDialogMode === "single" && currentTagFile) {
            await updateKnowledgeFileTagsApi(id, currentTagFile.id, nextTagIds);
        } else {
            await batchAddKnowledgeFileTagsApi(id, selectedFileObjs.map(file => file.id), nextTagIds);
            setSelectedFileObjs([]);
            setIsAllSelected(false);
        }
        setTagDialogOpen(false);
        loadTags();
        reload();
    };

    const handleRemoveFileTag = async (file: Record<string, any>, tagId: number) => {
        const nextTagIds = (file.tags || [])
            .filter((tag: KnowledgeTag) => tag.id !== tagId)
            .map((tag: KnowledgeTag) => tag.id);
        await updateKnowledgeFileTagsApi(id, file.id, nextTagIds);
        loadTags();
        reload();
    };

    // Strategy parsing
    const dataSouce = useMemo(() => {
        return datalist.map(el => {
            if (el.file_name.includes('xlsx', 'xls', 'csv') && el.parse_type !== "local" && el.parse_type !== "uns") {
                const excel_rule = JSON.parse(el.split_rule).excel_rule
                return {
                    ...el,
                    strategy: ['', t('everyRowsAsOneSegment', { count: excel_rule?.slice_length })]
                }
            }
            if (!el.split_rule) return {
                ...el,
                strategy: ['', '']
            }
            const rule = JSON.parse(el.split_rule)
            const { separator, separator_rule } = rule
            const data = separator.map((el, i) => `${separator_rule[i] === 'before' ? '✂️' : ''}${el}${separator_rule[i] === 'after' ? '✂️' : ''}`)
            return {
                ...el,
                strategy: [data.length > 2 ? data.slice(0, 2).join(',') : '', data.join(',')]
            }
        })
    }, [datalist, t])

    const splitRuleDesc = (el) => {
        if (!el.split_rule) return el.strategy[1].replace(/\n/g, '\\n')
        const suffix = el.file_name.split('.').pop().toUpperCase()
        const excel_rule = JSON.parse(el.split_rule).excel_rule
        if (!excel_rule) return el.strategy[1].replace(/\n/g, '\\n')
        return ['XLSX', 'XLS', 'CSV'].includes(suffix) ? t('everyRowsAsOneSegment', { count: excel_rule.slice_length }) : el.strategy[1].replace(/\n/g, '\\n')
    }

    // Check if there are selected parsing failed files
    const hasSelectedFailedFiles = useMemo(() => {
        return selectedFileObjs.some(file => file.status === 3);
    }, [selectedFileObjs]);

    const selectedTagFilterItems = useMemo(() => {
        return knowledgeTags.filter(tag => selectedTagFilters.includes(tag.id));
    }, [knowledgeTags, selectedTagFilters]);

    const removeTagFilter = (tagId: number) => {
        const nextTagFilters = selectedTagFilters.filter(id => id !== tagId);
        setSelectedTagFilters(nextTagFilters);
        setTempTagFilters(nextTagFilters);
        filterData({ status: selectedFilters, tag_ids: nextTagFilters });
        setSelectedFileObjs([]);
        setIsAllSelected(false);
    };

    useEffect(() => {
        if (isFilterOpen) {
            setTempFilters([...selectedFilters]);
        }
    }, [isFilterOpen, selectedFilters]);

    useEffect(() => {
        if (isTagFilterOpen) {
            setTempTagFilters([...selectedTagFilters]);
        }
    }, [isTagFilterOpen, selectedTagFilters]);

    useEffect(() => {
        loadTags();
    }, [id]);

    // Update select all status when page data changes
    useEffect(() => {
        setIsAllSelected(datalist.length > 0 && datalist.every(file =>
            selectedFileObjs.some(item => item.id === file.id)
        ));
    }, [datalist, selectedFileObjs]);

    // Handle dropdown menu close event
    const handleOpenChange = (open: boolean) => {
        if (!open && isFilterOpen) {
            applyFilters();
        }
        setIsFilterOpen(open);
    };

    useEffect(() => {
        // Load metadata when dialog opens and knowledge base ID exists
        if (metadataOpen && id) { // Note: dependency is metadataOpen, not open
            const fetchMetadata = async () => {
                try {
                    // Call API to get knowledge base details
                    const knowledgeDetails = await getKnowledgeDetailApi([id]);
                    const knowledgeDetail = knowledgeDetails[0]; // Get first knowledge base details
                    if (knowledgeDetail && knowledgeDetail.metadata_fields) {
                        setMetadataFields(knowledgeDetail.metadata_fields);
                    } else {
                        setMetadataFields([]); // Set to empty array if no metadata
                    }

                } catch (err: any) {
                    console.error("Metadata loading failed:", err);
                    // Can add user prompt here
                }
            };
            fetchMetadata();
        } else if (!metadataOpen) {
            // Clear metadata state when dialog closes
            setMetadataFields([]);
        }
    }, [metadataOpen, id]);

    return (
        <div className="relative">

            {loading && (
                <div className="absolute w-full h-full top-0 left-0 flex justify-center items-center z-10 bg-[rgba(255,255,255,0.6)] dark:bg-blur-shared">
                    <LoadingIcon />
                </div>
            )}

            <div className="mb-4 flex items-center gap-3">
                <div className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-md border border-input bg-background px-2 focus-within:border-primary">
                    <SearchInput
                        placeholder={t('searchFileName')}
                        className="w-[260px] shrink-0"
                        inputClassName="border-0 bg-transparent shadow-none focus-visible:ring-0"
                        onChange={(e) => {
                            search(e.target.value);
                            setSelectedFileObjs([]);
                            setIsAllSelected(false);
                        }}
                    />
                    <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
                        {selectedTagFilterItems.map(tag => (
                            <span
                                key={tag.id}
                                className="inline-flex h-7 max-w-[140px] shrink-0 items-center gap-1 rounded bg-[#F2F4F7] px-2 text-sm text-[#667085]"
                            >
                                <span className="truncate">{tag.name}</span>
                                <button
                                    type="button"
                                    className="rounded hover:bg-[#E4E7EC]"
                                    onClick={(e) => {
                                        e.stopPropagation();
                                        removeTagFilter(tag.id);
                                    }}
                                >
                                    <X size={14} />
                                </button>
                            </span>
                        ))}
                    </div>
                    <DropdownMenu open={isTagFilterOpen} onOpenChange={setIsTagFilterOpen}>
                        <DropdownMenuTrigger asChild>
                            <Button
                                variant="ghost"
                                className={`h-8 shrink-0 gap-1 px-2 ${selectedTagFilters.length > 0 ? 'text-blue-500' : ''}`}
                            >
                                <Tag size={16} />
                                {t("tag")}
                                <ChevronDown size={14} />
                            </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent
                            className="z-[1000] w-56 p-0 shadow-lg rounded-md border bg-white dark:bg-[#303134]"
                            align="end"
                        >
                            <div className="max-h-64 overflow-y-auto px-2 py-2">
                                {knowledgeTags.map(tag => (
                                    <div
                                        key={tag.id}
                                        className="flex items-center gap-2 px-2 py-1.5 hover:bg-gray-100 rounded cursor-pointer"
                                        onClick={(e) => {
                                            e.stopPropagation();
                                            toggleTagFilter(tag.id);
                                        }}
                                    >
                                        <input
                                            type="checkbox"
                                            checked={selectedTagFilters.includes(tag.id)}
                                            onChange={() => { }}
                                            className="h-4 w-4 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
                                        />
                                        <span className="text-sm truncate">{tag.name}</span>
                                    </div>
                                ))}
                                {knowledgeTags.length === 0 && (
                                    <div className="px-2 py-4 text-sm text-muted-foreground">{t("noTags")}</div>
                                )}
                            </div>
                        </DropdownMenuContent>
                    </DropdownMenu>
                </div>

                <Button
                    variant="outline"
                    onClick={() => setMetadataOpen(true)}
                    className="shrink-0 px-4 whitespace-nowrap"
                >
                    <ClipboardPenLine size={16} strokeWidth={1.5} className="mr-1" />
                    {t('metaData')}
                </Button>

                <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                        <Button variant="outline" className="shrink-0 gap-1 whitespace-nowrap">
                            {t("batchOperations")}
                            <ChevronDown size={14} />
                        </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent
                        className="z-[1000] w-36 p-1 shadow-lg rounded-md border bg-white dark:bg-[#303134]"
                        align="end"
                    >
                        <Tip content={!isEditable ? t('noOperationPermission') : selectedFileObjs.length === 0 ? t('selectFilesFirst') : ''} side='left'>
                            <button
                                type="button"
                                onClick={openBatchTagDialog}
                                disabled={!isEditable || selectedFileObjs.length === 0}
                                className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-gray-100 disabled:pointer-events-auto disabled:opacity-50"
                            >
                                <Tag size={16} />
                                {t("tag")}
                            </button>
                        </Tip>
                        <Tip content={!isEditable ? t('noOperationPermission') : selectedFileObjs.length === 0 ? t('selectFilesFirst') : ''} side='left'>
                            <button
                                type="button"
                                onClick={handleBatchDelete}
                                disabled={!isEditable || selectedFileObjs.length === 0}
                                className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-gray-100 disabled:pointer-events-auto disabled:opacity-50"
                            >
                                <Trash2 size={16} />
                                {t('delete')}
                            </button>
                        </Tip>
                        <Tip content={!isEditable ? t('noOperationPermission') : !hasSelectedFailedFiles ? t('selectFailedFilesFirst') : ''} side='left'>
                            <button
                                type="button"
                                onClick={handleBatchRetry}
                                disabled={!isEditable || !hasSelectedFailedFiles}
                                className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-gray-100 disabled:pointer-events-auto disabled:opacity-50"
                            >
                                <RotateCw size={16} />
                                {t('retry')}
                            </button>
                        </Tip>
                    </DropdownMenuContent>
                </DropdownMenu>

                {isEditable && (
                    <Link to={personalMode ? `/personal-knowledge/upload/${id}` : `/filelib/upload/${id}`} className="shrink-0">
                        <Button className="px-8">{t('uploadFile')}</Button>
                    </Link>
                )}
            </div>

            {/* Top action bar */}
            {false && selectedFileObjs.length > 0 && (
                <div className="absolute top-[-62px] left-0 right-0 flex justify-center items-center p-2 border-b z-10">
                    <div className="flex items-center">
                        <div className="flex gap-2">
                            <Tip content={!isEditable && t('noOperationPermission')} side='bottom'>
                                <Button
                                    variant="outline"
                                    onClick={handleBatchDelete}
                                    disabled={!isEditable}
                                    className="flex items-center gap-1 disabled:pointer-events-auto"
                                >
                                    <Trash2 size={16} />
                                    {t('delete')}
                                </Button>
                            </Tip>
                            {hasSelectedFailedFiles && (
                                <Tip content={!isEditable && t('noOperationPermission')} side='bottom'>
                                    <Button
                                        variant="outline"
                                        onClick={handleBatchRetry}
                                        disabled={!isEditable}
                                        className="flex items-center gap-1 disabled:pointer-events-auto"
                                    >
                                        <RotateCw size={16} />
                                        {t('retry')}
                                    </Button>
                                </Tip>
                            )}
                            <Tip content={!isEditable && t('noOperationPermission')} side='bottom'>
                                <Button
                                    variant="outline"
                                    onClick={openBatchTagDialog}
                                    disabled={!isEditable}
                                    className="flex items-center gap-1 disabled:pointer-events-auto"
                                >
                                    <Tag size={16} />
                                    {t("tag")}
                                </Button>
                            </Tip>
                        </div>
                    </div>
                </div>
            )}

            {false && (
            <div className="absolute right-0 top-[-62px] flex gap-4 items-center z-[60]">
                <SearchInput placeholder={t('searchFileName')} onChange={(e) => {
                    search(e.target.value);
                    setSelectedFileObjs([]);
                    setIsAllSelected(false);
                }} />
                <Button
                    variant="outline"
                    onClick={() => setMetadataOpen(true)}
                    className="px-4 whitespace-nowrap"
                >
                    <ClipboardPenLine size={16} strokeWidth={1.5} className="mr-1" />
                    {t('metaData')}
                </Button>
                <DropdownMenu open={isTagFilterOpen} onOpenChange={setIsTagFilterOpen}>
                    <DropdownMenuTrigger asChild>
                        <Button
                            variant="outline"
                            className={`px-3 whitespace-nowrap ${selectedTagFilters.length > 0 ? 'text-blue-500' : ''}`}
                        >
                            <Tag size={16} className="mr-1" />
                            {t("tag")}
                        </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent
                        className="z-[1000] w-56 p-0 shadow-lg rounded-md border bg-white dark:bg-[#303134]"
                        align="end"
                    >
                        <div className="max-h-64 overflow-y-auto px-2 py-2">
                            {knowledgeTags.map(tag => (
                                <div
                                    key={tag.id}
                                    className="flex items-center gap-2 px-2 py-1.5 hover:bg-gray-100 rounded cursor-pointer"
                                    onClick={(e) => {
                                        e.stopPropagation();
                                        setTempTagFilters(prev =>
                                            prev.includes(tag.id)
                                                ? prev.filter(v => v !== tag.id)
                                                : [...prev, tag.id]
                                        );
                                    }}
                                >
                                    <input
                                        type="checkbox"
                                        checked={tempTagFilters.includes(tag.id)}
                                        onChange={() => { }}
                                        className="h-4 w-4 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
                                    />
                                    <span className="text-sm truncate">{tag.name}</span>
                                </div>
                            ))}
                            {knowledgeTags.length === 0 && (
                                <div className="px-2 py-4 text-sm text-muted-foreground">{t("noTags")}</div>
                            )}
                        </div>
                        <div className="border-t border-gray-200"></div>
                        <div className="flex justify-around gap-2 px-3 py-2">
                            <Button
                                variant="ghost"
                                size="sm"
                                onClick={(e) => {
                                    e.stopPropagation();
                                    resetTagFilters();
                                }}
                                disabled={tempTagFilters.length === 0}
                            >
                                {t("reset")}
                            </Button>
                            <Button
                                size="sm"
                                onClick={(e) => {
                                    e.stopPropagation();
                                    applyTagFilters();
                                }}
                            >
                                {t("confirm")}
                            </Button>
                        </div>
                    </DropdownMenuContent>
                </DropdownMenu>
                {isEditable && (
                    <Link to={personalMode ? `/personal-knowledge/upload/${id}` : `/filelib/upload/${id}`}>
                        <Button className="px-8">{t('uploadFile')}</Button>
                    </Link>
                )}
            </div>
            )}

            <div className="h-[calc(100vh-180px)] overflow-y-auto pb-20">
                <Table>
                    <TableHeader>
                        <TableRow>
                            <TableHead className="min-w-[10px]">
                                <Checkbox
                                    checked={isCurrentPageAllSelected}
                                    onCheckedChange={toggleSelectAll}
                                />
                            </TableHead>
                            <TableHead className="min-w-[250px]">{t('fileName')}</TableHead>
                            <TableHead className="min-w-[110px]">{t('fileSize')}</TableHead>
                            <TableHead className="min-w-[180px]">{t('tag')}</TableHead>
                            <TableHead>{t('segmentationStrategy')}</TableHead>
                            <TableHead className="min-w-[100px]">{t('updateTime')}</TableHead>
                            <TableHead className="flex items-center gap-4 min-w-[130px]">
                                {t('status')}
                                <div className="relative">
                                    <DropdownMenu open={isFilterOpen} onOpenChange={handleOpenChange}>
                                        <DropdownMenuTrigger asChild>
                                            <Button
                                                variant="ghost"
                                                className={`flex items-center gap-1 ${selectedFilters.length > 0 ? 'text-blue-500' : ''}`}
                                            >
                                                <Filter size={16} />
                                            </Button>
                                        </DropdownMenuTrigger>
                                        <DropdownMenuContent
                                            className="z-[1000] h-full p-0 shadow-lg rounded-md border"
                                            style={{
                                                backgroundColor: 'white',
                                                opacity: 1,
                                            }}
                                            align="end"
                                        >
                                            <div className="px-2">
                                                {[
                                                    {
                                                        value: 2,
                                                        label: 'Completed',
                                                        color: 'text-green-500',
                                                        icon: (
                                                            <div className="flex items-center gap-2 mt-2">
                                                                <span className="size-[6px] rounded-full bg-green-500"></span>
                                                                <span className="font-[500] text-[14px] text-green-500 leading-[100%]">
                                                                    {t("completed")}
                                                                </span>
                                                            </div>
                                                        )
                                                    },
                                                    {
                                                        value: 1,
                                                        label: 'Parsing',
                                                        color: 'text-[#4D9BF0]',
                                                        icon: (
                                                            <div className="flex items-center gap-2 mt-2">
                                                                <span className="size-[6px] rounded-full bg-[#4D9BF0]"></span>
                                                                <span className="font-[500] text-[14px] text-[#4D9BF0] leading-[100%]">
                                                                    {t("parsing")}
                                                                </span>
                                                            </div>
                                                        )
                                                    },
                                                    {
                                                        value: 3,
                                                        label: 'Parse Failed',
                                                        color: 'text-red-500',
                                                        icon: (
                                                            <div className="flex items-center gap-2 mt-2">
                                                                <span className="size-[6px] rounded-full bg-red-500"></span>
                                                                <span className="font-[500] text-[14px] text-red-500 leading-[100%]">
                                                                    {t("parseFailed")}
                                                                </span>
                                                            </div>
                                                        )
                                                    }
                                                ].map(({ value, label, color, icon }) => (
                                                    <div
                                                        key={value}
                                                        className="flex items-center gap-3 px-2 py-1.5 hover:bg-gray-100 rounded cursor-pointer"
                                                        onClick={(e) => {
                                                            e.stopPropagation();
                                                            setTempFilters(prev =>
                                                                prev.includes(value)
                                                                    ? prev.filter(v => v !== value)
                                                                    : [...prev, value]
                                                            );
                                                        }}
                                                    >
                                                        <input
                                                            type="checkbox"
                                                            checked={tempFilters.includes(value)}
                                                            onChange={() => { }}
                                                            className="h-4 w-4 mt-2 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
                                                        />
                                                        <div className="flex items-center gap-2">
                                                            {icon}
                                                        </div>
                                                    </div>
                                                ))}
                                            </div>
                                            <div className="border-t border-gray-200"></div>
                                            <div className="flex justify-around gap-2 px-3 py-2">
                                                <Button
                                                    variant="ghost"
                                                    size="sm"
                                                    onClick={(e) => {
                                                        e.stopPropagation()
                                                        resetFilters()
                                                    }}
                                                    disabled={tempFilters.length === 0}
                                                >
                                                    {t("reset")}
                                                </Button>
                                                <Button
                                                    size="sm"
                                                    onClick={(e) => {
                                                        e.stopPropagation()
                                                        applyFilters()
                                                    }}
                                                >
                                                    {t("confirm")}
                                                </Button>
                                            </div>
                                        </DropdownMenuContent>
                                    </DropdownMenu>
                                </div>
                            </TableHead>
                            <TableHead className="w-[132px] text-right pr-6">{t('operations')}</TableHead>
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {dataSouce.map(el => (
                            <TableRow
                                key={el.id}
                                onClick={() => {
                                    if (selectedFileObjs.length === 0 && el.status !== 3 && el.status !== 1) {
                                        onPreview(el.id);
                                    }
                                }}
                                className={selectedFileObjs.some(file => file.id === el.id) ? 'bg-blue-50' : ''}
                            >
                                <TableCell>
                                    <Checkbox
                                        checked={selectedFileObjs.some(file => file.id === el.id)}
                                        onCheckedChange={(checked) => {
                                            toggleSelectFile(el, checked as boolean);
                                        }}
                                        onClick={(e) => e.stopPropagation()}
                                    />
                                </TableCell>
                                <TableCell className="min-w-[250px]">
                                    <Tip content={el.file_name} align="start" >
                                        <div className="flex items-center gap-2">
                                            <FileIcon
                                                type={el.file_name.split('.').pop().toLowerCase() || 'txt'}
                                                className="size-[30px] min-w-[30px]"
                                            />
                                            {truncateString(el.file_name, 35)}
                                        </div>
                                    </Tip>
                                </TableCell>
                                <TableCell className="text-muted-foreground">
                                    {formatFileSize(el.file_size)}
                                </TableCell>
                                <TableCell>
                                    <div className="flex items-center gap-1 flex-wrap max-w-[220px]">
                                        {(el.tags || []).slice(0, 3).map((tag: KnowledgeTag) => (
                                            <span key={tag.id} className="group relative inline-flex">
                                                <Badge variant="secondary" className="max-w-[90px] truncate pr-4">
                                                    {tag.name}
                                                </Badge>
                                                {isEditable && (
                                                    <button
                                                        type="button"
                                                        className="absolute -right-1 -top-1 hidden size-4 items-center justify-center rounded-full bg-red-500 text-white shadow-sm group-hover:flex"
                                                        onClick={(e) => {
                                                            e.stopPropagation();
                                                            captureAndAlertRequestErrorHoc(handleRemoveFileTag(el, tag.id));
                                                        }}
                                                        title={t("deleteTag")}
                                                    >
                                                        <X size={10} />
                                                    </button>
                                                )}
                                            </span>
                                        ))}
                                        {(el.tags || []).length > 3 && (
                                            <span className="text-xs text-muted-foreground">+{(el.tags || []).length - 3}</span>
                                        )}
                                        <Tip content={!isEditable && t('noOperationPermission')} side='top'>
                                            <Button
                                                variant="ghost"
                                                size="icon"
                                                disabled={!isEditable}
                                                className="size-7 disabled:pointer-events-auto"
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    openSingleTagDialog(el);
                                                }}
                                                title={t("addTag")}
                                            >
                                                <Tag size={14} />
                                            </Button>
                                        </Tip>
                                    </div>
                                </TableCell>
                                <TableCell>
                                    {el.strategy[0] ? (
                                        <TooltipProvider delayDuration={100}>
                                            <Tooltip>
                                                <TooltipTrigger className="truncate max-w-[106px]">{el.strategy[1].replace(/\n/g, '\\n')}</TooltipTrigger>
                                                <TooltipContent>
                                                    <div className="max-w-96 text-left break-all whitespace-normal">{el.strategy[1].replace(/\n/g, '\\n')}</div>
                                                </TooltipContent>
                                            </Tooltip>
                                        </TooltipProvider>
                                    ) : splitRuleDesc(el)}
                                </TableCell>
                                <TableCell>{el.update_time.replace('T', ' ')}</TableCell>

                                <TableCell>
                                    <StatusIndicator status={el.status} remark={el.remark} />
                                </TableCell>
                                <TableCell className="text-right">
                                    <div className="flex items-center justify-end gap-1">
                                        {el.status === 3 && (
                                            <Tip content={!isEditable && t('noOperationPermission')} side='top'>
                                                <Button
                                                    variant="ghost"
                                                    size="icon"
                                                    disabled={!isEditable}
                                                    onClick={(e) => {
                                                        e.stopPropagation();
                                                        handleRetry([el]); // Single retry passes complete object
                                                    }}
                                                    className="disabled:pointer-events-auto"
                                                    title={t('retry')}
                                                >
                                                    <RotateCw size={16} />
                                                </Button>
                                            </Tip>
                                        )}
                                        <Button
                                            variant="ghost"
                                            size="icon"
                                            className="size-8"
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                handleDownload(el);
                                            }}
                                        >
                                            <Download size={16} />
                                        </Button>
                                        <Button
                                            variant="ghost"
                                            size="icon"
                                            className="size-8 disabled:pointer-events-auto"
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                openSingleTagDialog(el);
                                            }}
                                            disabled={!isEditable}
                                        >
                                            <Tag size={16} />
                                        </Button>
                                        <Button
                                            variant="ghost"
                                            size="icon"
                                            className="size-8 text-red-600 disabled:pointer-events-auto"
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                handleDelete(el.id);
                                            }}
                                            disabled={!isEditable}
                                        >
                                            <Trash2 size={16} />
                                        </Button>
                                    </div>
                                </TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </div>
            <div className="bisheng-table-footer px-6">
                <p></p>
                <div>
                    <AutoPagination
                        page={page}
                        pageSize={pageSize}
                        total={total}
                        onChange={(newPage) => setPage(newPage)}
                    />
                </div>
            </div>
            <MetadataManagementDialog
                open={metadataOpen}
                onOpenChange={() => setMetadataOpen(false)}
                onSave={() => { }}
                hasManagePermission={isEditable}
                id={id}
                initialMetadata={metadataFields}
            />
            <FileTagDialog
                open={tagDialogOpen}
                onOpenChange={setTagDialogOpen}
                tags={knowledgeTags}
                initialTagIds={tagDialogMode === "single" && currentTagFile
                    ? (currentTagFile.tags || []).map((tag: KnowledgeTag) => tag.id)
                    : []}
                title={tagDialogMode === "single" ? t("fileTag") : t("batchTagging")}
                onSave={(tagIds, newTagName) => {
                    captureAndAlertRequestErrorHoc(handleSaveTags(tagIds, newTagName));
                }}
            />
        </div>

    )
}
