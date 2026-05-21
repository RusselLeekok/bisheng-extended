import { BookIcon } from "@/components/bs-icons/knowledge";
import { LoadIcon, LoadingIcon } from "@/components/bs-icons/loading";
import { bsConfirm } from "@/components/bs-ui/alertDialog/useConfirm";
import { Button } from "@/components/bs-ui/button";
import {
    Dialog,
    DialogClose,
    DialogContent,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from "@/components/bs-ui/dialog";
import { Input, SearchInput, Textarea } from "@/components/bs-ui/input";
import AutoPagination from "@/components/bs-ui/pagination/autoPagination";
import { Select, SelectContent, SelectItem, SelectTrigger } from "@/components/bs-ui/select";
import {
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from "@/components/bs-ui/table";
import { toast, useToast } from "@/components/bs-ui/toast/use-toast";
import Tip from "@/components/bs-ui/tooltip/tip";
import { createFileLib, deleteFileLib, readFileLibDatabase, updateKnowledge } from "@/controllers/API";
import { getKnowledgeModelConfig } from "@/controllers/API/finetune";
import { captureAndAlertRequestErrorHoc } from "@/controllers/request";
import { CircleAlert, Ellipsis, Settings, Trash2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useModel } from "../ModelPage/manage";
import { ModelSelect } from "../ModelPage/manage/tabs/WorkbenchModel";

const PERSONAL_KNOWLEDGE_TYPE = 2;
const PAGE_SIZE = 20;

const notifyKnowledgeListChanged = () => {
    const payload = {
        type: "knowledge-list:changed",
        scope: "personal",
        time: Date.now(),
    };

    window.dispatchEvent(new CustomEvent("knowledge-list:changed", { detail: payload }));

    if (window.parent && window.parent !== window) {
        window.parent.postMessage(payload, window.location.origin);
    }

    if (window.opener) {
        window.opener.postMessage(payload, window.location.origin);
    }

    localStorage.setItem("knowledge-list:changed", JSON.stringify(payload));
};

function PersonalKnowledgeDialog({
    datalist,
    open,
    onOpenChange,
    onLoadEnd,
    mode = "create",
    currentLib = null,
}) {
    const { t } = useTranslation("knowledge");
    const navigate = useNavigate();
    const nameRef = useRef(null);
    const descRef = useRef(null);
    const [modelId, setModelId] = useState("");
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [isModelChanged, setIsModelChanged] = useState(false);
    const [error, setError] = useState({ name: false, desc: false });
    const { embeddings, isLoading } = useModel();
    const { toast: showToast } = useToast();

    useEffect(() => {
        if (!open) return;

        const fetchModelData = async () => {
            try {
                if (mode === "create") {
                    const config = await getKnowledgeModelConfig();
                    setModelId(config.embedding_model_id);
                    return;
                }

                setModelId(currentLib?.model || "");
                setTimeout(() => {
                    if (nameRef.current) nameRef.current.value = currentLib?.name || "";
                    if (descRef.current) descRef.current.value = currentLib?.description || "";
                }, 0);
            } catch (error) {
                console.error("Failed to load model data:", error);
                showToast({ variant: "error", description: t("loadModelError") });
            }
        };

        fetchModelData();
    }, [currentLib, mode, open, showToast, t]);

    useEffect(() => {
        if (open) return;
        setModelId("");
        setIsSubmitting(false);
        setIsModelChanged(false);
        setError({ name: false, desc: false });
    }, [open]);

    const handleError = (message) => {
        toast({
            variant: "error",
            description: message,
        });
    };

    const handleSubmit = async (isImport = false) => {
        const name = nameRef.current?.value || "";
        let description = descRef.current?.value || "";

        const defaultDescPrefix = t("defaultDescPrefix");
        const defaultDescSuffix = t("defaultDescSuffix");
        const maxNameLengthForDefaultDesc = 200 - defaultDescPrefix.length - defaultDescSuffix.length;

        if (!description && name.length <= maxNameLengthForDefaultDesc) {
            description = `${defaultDescPrefix}${name}${defaultDescSuffix}`;
        }

        if (!name) {
            handleError(t("lib.enterLibraryName", { ns: "bs" }));
            return;
        }
        if (name.length > 200) {
            handleError(t("nameExceedsLimit"));
            return;
        }
        if (descRef.current?.value && description.length > 200) {
            handleError(t("lib.descriptionLimit", { ns: "bs" }));
            return;
        }
        if (!modelId) {
            handleError(t("noAvailableModels"));
            return;
        }

        const isEditMode = mode === "edit" && currentLib;
        const nameUnchanged = isEditMode && name === currentLib.name;
        if (!nameUnchanged && datalist.find((item) => item.name === name && item.id !== currentLib?.id)) {
            handleError(t("lib.nameExists", { ns: "bs" }));
            return;
        }

        setIsSubmitting(true);
        if (mode === "create") {
            await captureAndAlertRequestErrorHoc(createFileLib({
                name,
                description,
                model: modelId,
                type: PERSONAL_KNOWLEDGE_TYPE,
            }).then((res) => {
                window.libname = [name, description];
                onOpenChange(false);
                onLoadEnd();
                notifyKnowledgeListChanged();
                navigate(isImport ? `/personal-knowledge/upload/${res.id}` : `/personal-knowledge/${res.id}`);
            })).finally(() => setIsSubmitting(false));
            return;
        }

        await captureAndAlertRequestErrorHoc(updateKnowledge({
            model_id: modelId,
            model_type: "embedding",
            knowledge_id: currentLib.id,
            knowledge_name: name,
            description,
        }).then(() => {
            showToast({ variant: "success", description: t("updateSuccess") });
            onOpenChange(false);
            onLoadEnd();
            notifyKnowledgeListChanged();
        }).catch((error) => {
            showToast({ variant: "error", description: error || t("updateFailed") });
            onOpenChange(false);
        })).finally(() => setIsSubmitting(false));
    };

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-[625px]">
                <DialogHeader>
                    <DialogTitle>{mode === "create" ? t("lib.createLibrary", { ns: "bs" }) : t("knowledgeBaseSettings")}</DialogTitle>
                </DialogHeader>
                <div className="flex flex-col gap-4 py-2">
                    {mode === "edit" && currentLib && (
                        <div className="space-y-4">
                            <div className="flex items-center gap-48">
                                <label className="bisheng-label text-sm text-gray-500">{t("lib.knowledgeBaseId", { ns: "bs" })}</label>
                                <div className="text-sm">{currentLib.id}</div>
                            </div>
                            <div className="flex items-center gap-48">
                                <label className="bisheng-label text-sm text-gray-500">{t("createTime", { ns: "bs" })}</label>
                                <div className="text-sm">{currentLib.create_time?.replace("T", " ")}</div>
                            </div>
                        </div>
                    )}
                    <div>
                        <label htmlFor="name" className="bisheng-label">{t("system.libraryName", { ns: "bs" })}</label>
                        <span className="text-red-500">*</span>
                        <Input
                            name="name"
                            ref={nameRef}
                            defaultValue={mode === "edit" && currentLib ? currentLib.name : ""}
                            placeholder={t("lib.enterLibraryName", { ns: "bs" })}
                            className={`col-span-3 ${error.name && "border-red-400"}`}
                        />
                    </div>
                    <div>
                        <label htmlFor="desc" className="bisheng-label">{t("lib.desc", { ns: "bs" })}</label>
                        <Textarea
                            id="desc"
                            ref={descRef}
                            defaultValue={mode === "edit" && currentLib ? currentLib.description : ""}
                            placeholder={t("enterKnowledgeBaseDescription")}
                            rows={8}
                            className={`col-span-3 ${error.desc && "border-red-400"}`}
                        />
                    </div>
                    <div>
                        <label htmlFor="model" className="bisheng-label">{t("lib.embeddingModelSelection", { ns: "bs" })}</label>
                        {isLoading ? (
                            <div className="flex items-center gap-2 p-3 border rounded-md bg-gray-50">
                                <LoadIcon className="w-4 h-4 animate-spin" />
                                <span className="text-sm text-gray-600">{t("loadingModelList")}</span>
                            </div>
                        ) : embeddings.length > 0 ? (
                            <ModelSelect
                                key={`model-select-${modelId}`}
                                label=""
                                close
                                value={modelId}
                                options={embeddings}
                                onChange={(value) => {
                                    setModelId(value);
                                    if (mode === "edit") setIsModelChanged(true);
                                }}
                            />
                        ) : (
                            <div className="p-3 border rounded-md bg-gray-50 text-sm text-gray-600">
                                {t("noAvailableModels")}
                            </div>
                        )}
                        {mode === "edit" && isModelChanged && (
                            <p className="text-red-500 text-sm mt-1 flex items-center gap-1">
                                <CircleAlert className="w-4 h-4" color="#ef4444" />
                                {t("embeddingModelChangeWarning")}
                            </p>
                        )}
                    </div>
                </div>
                <DialogFooter>
                    <DialogClose>
                        <Button variant="outline" className="px-8 h-8">{t("cancel")}</Button>
                    </DialogClose>
                    {mode === "create" ? (
                        <>
                            <Button
                                variant="outline"
                                className="px-8 h-8 flex"
                                onClick={() => handleSubmit(false)}
                                disabled={isSubmitting}
                            >
                                {isSubmitting && <LoadIcon className="mr-1" />}
                                {t("finishCreate")}
                            </Button>
                            <Button
                                type="submit"
                                className="px-8 h-8 flex"
                                onClick={() => handleSubmit(true)}
                                disabled={isSubmitting}
                            >
                                {isSubmitting && <LoadIcon className="mr-1" />}
                                {t("createImport", { ns: "bs" })}
                            </Button>
                        </>
                    ) : (
                        <Button
                            type="submit"
                            className="px-8 h-8 flex"
                            onClick={() => handleSubmit(false)}
                            disabled={isSubmitting}
                        >
                            {isSubmitting && <LoadIcon className="mr-1" />}
                            {t("confirm")}
                        </Button>
                    )}
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export default function PersonalKnowledgePage() {
    const { t } = useTranslation("knowledge");
    const navigate = useNavigate();
    const [searchParams] = useSearchParams();
    const isEmbed = searchParams.get("embed") === "1";
    const { message } = useToast();
    const [loading, setLoading] = useState(false);
    const [keyword, setKeyword] = useState("");
    const [page, setPage] = useState(1);
    const [knowledgeList, setKnowledgeList] = useState<any[]>([]);
    const [total, setTotal] = useState(0);
    const [open, setOpen] = useState(false);
    const [settingsOpen, setSettingsOpen] = useState(false);
    const [currentLib, setCurrentLib] = useState(null);
    const [actionMenuKey, setActionMenuKey] = useState(0);

    const resetActionMenu = () => {
        setActionMenuKey((value) => value + 1);
    };

    const loadList = useCallback(() => {
        setLoading(true);
        captureAndAlertRequestErrorHoc(readFileLibDatabase({
            page,
            pageSize: PAGE_SIZE,
            name: keyword,
            type: PERSONAL_KNOWLEDGE_TYPE,
        }).then((res) => {
            setKnowledgeList(res.data || []);
            setTotal(res.total || 0);
        }).finally(() => {
            setLoading(false);
        }));
    }, [keyword, page]);

    useEffect(() => {
        loadList();
    }, [loadList]);

    const handleDelete = (id) => {
        bsConfirm({
            title: t("prompt", { ns: "bs" }),
            desc: "确认删除该知识库?",
            okTxt: t("delete"),
            onCancel: resetActionMenu,
            onClose: resetActionMenu,
            onOk(next) {
                captureAndAlertRequestErrorHoc(deleteFileLib(id).then(() => {
                    message({ variant: "success", description: "删除成功" });
                    loadList();
                    notifyKnowledgeListChanged();
                    resetActionMenu();
                })).finally(() => next());
            },
        });
    };

    const handleOpenSettings = (item) => {
        setCurrentLib(item);
        setSettingsOpen(true);
        resetActionMenu();
    };

    return (
        <div className={`relative w-full bg-background-login px-2 pt-4 ${isEmbed ? "flex h-screen flex-col overflow-hidden px-4 pb-3" : "min-h-screen"}`}>
            {loading && (
                <div className="absolute w-full h-full top-0 left-0 flex justify-center items-center z-10 bg-[rgba(255,255,255,0.6)] dark:bg-blur-shared">
                    <LoadingIcon />
                </div>
            )}

            <div className={`w-full ${isEmbed ? "flex min-h-0 flex-1 flex-col" : "mb-[40px]"}`}>
                <div className={`flex items-start justify-end ${isEmbed ? "shrink-0" : ""}`}>
                    <div className="flex items-center gap-4">
                        <SearchInput
                            placeholder={t("lib.searchPlaceholder", { ns: "bs" })}
                            onChange={(event) => {
                                setPage(1);
                                setKeyword(event.target.value);
                            }}
                        />
                        <Button className="px-8 text-[#FFFFFF]" onClick={() => setOpen(true)}>
                            {t("create", { ns: "bs" })}
                        </Button>
                    </div>
                </div>

                <div className={isEmbed ? "mt-4 flex min-h-0 flex-1 flex-col" : undefined}>
                    <div className={isEmbed ? "min-h-0 flex-1 overflow-y-auto pb-3" : "h-[calc(100vh-128px)] overflow-y-auto pb-20"}>
                        <Table noScroll>
                            <TableHeader>
                                <TableRow>
                                    <TableHead>{t("lib.libraryName", { ns: "bs" })}</TableHead>
                                    <TableHead>{t("updateTime")}</TableHead>
                                    <TableHead>{t("lib.createUser", { ns: "bs" })}</TableHead>
                                    <TableHead className="text-right">{t("operations")}</TableHead>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {knowledgeList.map((item) => (
                                    <TableRow
                                        key={item.id}
                                        className="cursor-pointer"
                                        onClick={() => {
                                            window.libname = [item.name, item.description];
                                            navigate(`/personal-knowledge/${item.id}`);
                                        }}
                                    >
                                        <TableCell className="font-medium max-w-[200px]">
                                            <div className="flex items-center gap-2">
                                                <div className="flex items-center justify-center size-12 text-white rounded-[4px] w-[40px] h-[40px]">
                                                    <BookIcon className="text-primary size-10" />
                                                </div>
                                                <div>
                                                    <div className="truncate max-w-[500px] w-[264px] text-[14px] font-medium pt-2">
                                                        {item.name || "Personal Knowledge Base"}
                                                    </div>
                                                    <Tip side="top" content={item.description?.length > 30 ? item.description : ""}>
                                                        <div className="truncate max-w-[500px] text-[12px] text-[#5A5A5A] pt-1">
                                                            {item.description || ""}
                                                        </div>
                                                    </Tip>
                                                </div>
                                            </div>
                                        </TableCell>
                                        <TableCell className="text-[#5A5A5A]">
                                            {item.update_time ? item.update_time.replace("T", " ") : "--"}
                                        </TableCell>
                                        <TableCell className="max-w-[300px] break-all">
                                            <div className="truncate-multiline text-[#5A5A5A]">{item.user_name || "--"}</div>
                                        </TableCell>
                                        <TableCell className="text-right" onClick={(event) => event.stopPropagation()}>
                                            <div className="flex items-center justify-end gap-2">
                                                <Select
                                                    key={`${item.id}-${actionMenuKey}`}
                                                    onValueChange={(value) => {
                                                        if (value === "set") handleOpenSettings(item);
                                                        if (value === "delete") handleDelete(item.id);
                                                    }}
                                                >
                                                    <SelectTrigger
                                                        showIcon={false}
                                                        className="size-10 px-2 bg-transparent border-none shadow-none hover:bg-gray-300 flex items-center justify-center duration-200"
                                                    >
                                                        <Ellipsis size={24} color="#a69ba2" strokeWidth={1.75} />
                                                    </SelectTrigger>
                                                    <SelectContent onClick={(event) => event.stopPropagation()} className="z-50">
                                                        <SelectItem value="set" showIcon={false}>
                                                            <div className="flex gap-2 items-center">
                                                                <Settings className="w-4 h-4" />
                                                                {t("settings")}
                                                            </div>
                                                        </SelectItem>
                                                        <SelectItem value="delete" showIcon={false}>
                                                            <div className="flex gap-2 items-center">
                                                                <Trash2 className="w-4 h-4" />
                                                                {t("delete")}
                                                            </div>
                                                        </SelectItem>
                                                    </SelectContent>
                                                </Select>
                                            </div>
                                        </TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </div>
                    <div className={isEmbed ? "flex h-14 shrink-0 items-center justify-between bg-background-login px-4" : "bisheng-table-footer px-6 bg-background-login"}>
                        <p className="desc">{t("lib.libraryCollection", { ns: "bs" })}</p>
                        <div>
                            <AutoPagination
                                page={page}
                                pageSize={PAGE_SIZE}
                                total={total}
                                onChange={(newPage) => setPage(newPage)}
                            />
                        </div>
                    </div>
                </div>
            </div>

            <PersonalKnowledgeDialog
                datalist={knowledgeList}
                open={open}
                onOpenChange={setOpen}
                onLoadEnd={loadList}
                mode="create"
            />

            {settingsOpen && (
                <PersonalKnowledgeDialog
                    datalist={knowledgeList}
                    open={settingsOpen}
                    onOpenChange={setSettingsOpen}
                    onLoadEnd={loadList}
                    mode="edit"
                    currentLib={currentLib}
                />
            )}
        </div>
    );
}
