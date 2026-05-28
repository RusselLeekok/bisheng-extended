import ApiMainPage from "@/components/bs-comp/apiComponent";
import { useMessageStore } from "@/components/bs-comp/chatComponent/messageStore";
import { Button } from "@/components/bs-ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/bs-ui/dialog";
import { useToast } from "@/components/bs-ui/toast/use-toast";
import { changeAssistantStatusApi, saveAssistanttApi } from "@/controllers/API/assistant";
import { checkAppEditPermission } from "@/controllers/API/flow";
import { captureAndAlertRequestErrorHoc } from "@/controllers/request";
import { useAssistantStore } from "@/store/assistantStore";
import { OnlineState } from "@/types/flow";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation } from "react-router";
import { unstable_useBlocker as useBlocker, useNavigate, useParams } from "react-router-dom";
import Header from "./Header";
import Prompt from "./Prompt";
import Setting from "./Setting";
import TestChat from "./TestChat";

export default function editAssistant() {
    const { t } = useTranslation()
    const { id: routeId } = useParams()
    const navigate = useNavigate()
    const location = useLocation();
    const { state } = location;
    const loca = state?.flow; // Get the passed flow data

    // assistant data
    const { assistantState, changed, loadAssistantState, changeStatus, saveAfter, destroy, dispatchAssistant } = useAssistantStore()
    const { startNewRound, insetSystemMsg, insetBsMsg, destory, setShowGuideQuestion } = useMessageStore()
    const [checking, setChecking] = useState(true)

    const replaceAssistantPath = (displayAssistantId?: string) => {
        if (!displayAssistantId) return;
        const nextPath = `/assistant/${displayAssistantId}`;
        if (location.pathname !== nextPath) {
            navigate(nextPath, { replace: true });
        }
    }

    const flowInit = async () => {
        if (!routeId) return;
        if (assistantState?.id && (assistantState.id === routeId || assistantState.assistant_code === routeId)) {
            replaceAssistantPath(assistantState.assistant_code || String(assistantState.id));
            setChecking(false);
            return;
        }

        await checkAppEditPermission(routeId, 5)

        loadAssistantState(routeId, 'v1').then((res) => {
            setChecking(false)
            replaceAssistantPath(res.assistant_code || res.id)
            setShowGuideQuestion(true)
            setGuideQuestion(res.guide_question?.filter((item) => item) || [])
            res.guide_word && insetBsMsg(res.guide_word)
        })
    }

    useEffect(() => {
        flowInit()
    }, [routeId])

    // Store displayed guide words independently
    const [guideQuestion, setGuideQuestion] = useState([])
    const [openChat, setOpenChat] = useState(true)
    const handleStartChat = async (save) => {
        if (!handleCheck()) return
        destory()
        setOpenChat(false)
        save ? await handleSave(true) : await new Promise((resolve) => setTimeout(resolve, 0))
        saveAfter()
        startNewRound(t('build.configurationUpdated'))
        setGuideQuestion(assistantState.guide_question.filter((item) => item))
        assistantState.guide_word && insetBsMsg(assistantState.guide_word)
        setOpenChat(true)
    }

    const { message, toast } = useToast()
    // Save assistant details
    const handleSave = async (showMessage = false, assistantOverride: any = null) => {
        if (!handleCheck()) return
        const currentAssistant = assistantOverride || assistantState
        const res = await captureAndAlertRequestErrorHoc(saveAssistanttApi({
            ...currentAssistant,
            flow_list: currentAssistant.flow_list.map(item => item.id),
            tool_list: currentAssistant.tool_list.map(item => item.id),
            knowledge_list: currentAssistant.knowledge_list.map(item => item.id),
            guide_question: currentAssistant.guide_question.filter((item) => item),
            logo: currentAssistant.viewLogo ? currentAssistant.logo : '',
        })).then(res => {
            if (!res) return
            dispatchAssistant('setBaseInfo', {
                ...res,
                assistant_code: res.assistant_code || ''
            })
            replaceAssistantPath(res.assistant_code || res.id)
            showMessage && message({
                title: t('prompt'),
                variant: 'success',
                description: t('skills.saveSuccessful')
            })
            return res
        })
        if (res) saveAfter()
        return res || false
    }

    // Publish assistant online
    const handleOnline = async (online) => {
        if (!handleCheck()) return
        if (online) {
            await handleSave()
            await captureAndAlertRequestErrorHoc(changeAssistantStatusApi(assistantState.id, 2)).then(res => {
                if (res === false) return
                message({
                    title: t('prompt'),
                    variant: 'success',
                    description: t('skills.onlineSuccessful')
                })
            })
            setTimeout(() => {
                navigate('/build')
            }, 1200);
        } else {
            captureAndAlertRequestErrorHoc(changeAssistantStatusApi(assistantState.id, 1)).then(res => {
                if (res === false) return
                changeStatus(1)
            })
        }
    }

    // Validate assistant data
    const handleCheck = () => {
        const errors = []
        if (
            assistantState.max_token === undefined ||
            !Number.isInteger(assistantState.max_token) ||
            assistantState.max_token < 0 ||
            assistantState.max_token > 100 * 10000
        ) {
            errors.push(t('skills.chatHistoryMaxToken'));
        }
        if (!assistantState.model_name) {
            errors.push(t('build.modelRequired'))
        }
        if (assistantState.guide_question.some(que => que.length > 50)) {
            errors.push(t('skills.guideQuestions50'))
        }
        if (assistantState.guide_word.length > 1000) {
            errors.push(t('skills.promptWords1000'))
        }

        if (errors.length) {
            message({
                title: t('prompt'),
                variant: 'error',
                description: errors
            })
            return false
        }
        return true
    }

    // Cleanup
    useEffect(() => {
        return destroy
    }, [])

    const [showApiPage, setShowApiPage] = useState(false)
    // Save on leave
    const blocker = useBeforeUnload(changed, checking)
    const handleSaveAndClose = async () => {
        await handleSave(true)
        blocker.proceed?.()
    }

    if (checking) return null

    return <div className="bg-background-main">
                <Header loca={loca} onSave={handleSave} onLine={handleOnline} onTabChange={(t) => setShowApiPage(t === 'api')}></Header>
        <div className="h-[calc(100vh-70px)]">
            <div className={`flex h-full ${showApiPage ? 'hidden' : ''}`}>
                <div className="w-[60%]">
                    <div className="text-md font-medium leading-none p-4 shadow-sm">{t('build.assistantConfiguration')}</div>
                    <div className="flex h-[calc(100vh-120px)]">
                        <Prompt></Prompt>
                        <Setting></Setting>
                    </div>
                </div>
                <div className="w-[40%] h-full bg-[#fff] dark:bg-background-main relative">
                    {openChat && <TestChat guideQuestion={guideQuestion} assisId={assistantState.id || routeId} onClear={() => handleStartChat(false)}></TestChat>}
                    {/* Mask button triggered by changes to save */}
                    {changed && <div className="absolute w-full bottom-0 h-60" onClick={() => handleStartChat(true)}></div>}
                </div>
            </div>
            <div className={`h-full ${showApiPage ? '' : 'hidden'}`}>
                <ApiMainPage />
            </div>
        </div>
        <Dialog open={blocker.state === "blocked"}>
            <DialogContent className="sm:max-w-[425px]" close={false}>
                <DialogHeader>
                    <DialogTitle>{t('prompt')}</DialogTitle>
                    <DialogDescription>{assistantState.status === OnlineState.OnLine ? t('build.assistantOnlineNoEdit') : t('build.unsavedChangesLeave')}</DialogDescription>
                </DialogHeader>
                <DialogFooter>
                    {
                        assistantState.status !== OnlineState.OnLine && <Button className="leave h-8" onClick={handleSaveAndClose}>
                            {t('build.leaveAndSave')}
                        </Button>
                    }
                    <Button className="h-8" variant="destructive" onClick={() => blocker.proceed?.()}>
                        {t('build.leaveWithoutSave')}
                    </Button>
                    <Button className="h-8" variant="outline" onClick={() => {
                        blocker.reset?.()
                    }}>
                        {t('cancel')}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    </div>
};


// Save prompt when leaving page
const useBeforeUnload = (changed, checking) => {
    const { t } = useTranslation()

    // Prompt to save when leaving
    useEffect(() => {
        if (checking) return // Don't prompt when checking permissions
        const fun = (e) => {
            var confirmationMessage = `${t('flow.unsavedChangesConfirmation')}`;
            (e || window.event).returnValue = confirmationMessage; // Compatible with different browsers
            return confirmationMessage;
        }
        window.addEventListener('beforeunload', fun);
        return () => { window.removeEventListener('beforeunload', fun) }
    }, [checking])

    return useBlocker(changed);
}
