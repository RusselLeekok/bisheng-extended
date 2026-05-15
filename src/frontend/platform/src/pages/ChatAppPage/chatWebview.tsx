import { compactShareTheme, parseShareTheme, ShareTheme } from "@/components/bs-comp/chatComponent/shareTheme";
import { getShareThemeApi, ShareThemeResourceType } from "@/controllers/API/shareTheme";
import { userContext } from "@/contexts/userContext";
import { AppNumType } from "@/types/app";
import { useContext, useEffect, useMemo, useState } from "react";
import { useLocation, useParams } from "react-router-dom";
import ChatPanne from "./components/ChatPanne";

export default function ChatPro({ type = AppNumType.SKILL }) {
    const { id: flowId } = useParams()
    const location = useLocation();
    const { user } = useContext(userContext);
    const searchParams = new URLSearchParams(location.search);
    const legacyTheme = useMemo(() => parseShareTheme(searchParams.get('theme')), [location.search])
    const resourceType: ShareThemeResourceType = type === AppNumType.FLOW ? 'flow' : type === AppNumType.ASSISTANT ? 'assistant' : 'skill'
    const [shareTheme, setShareTheme] = useState<ShareTheme>({})
    const [data, setData] = useState<any>(null)

    useEffect(() => {
        if (!flowId) return;
        setData({ id: flowId, chatId: `${flowId.replaceAll('-', '')}_${user.user_id}`, type })
    }, [flowId, type, user.user_id])

    useEffect(() => {
        if (!flowId) return;

        let active = true;
        getShareThemeApi(resourceType, flowId)
            .then((res) => {
                if (!active) return;
                const dbTheme = res?.theme || {};
                setShareTheme(Object.keys(compactShareTheme(dbTheme)).length ? dbTheme : legacyTheme);
            })
            .catch(() => {
                if (active) setShareTheme(legacyTheme);
            });

        return () => {
            active = false;
        };
    }, [flowId, legacyTheme, resourceType])

    if (!flowId) return <div>资源不存在</div>
    if (!data) return null

    return <ChatPanne data={data} version="v2" shareTheme={shareTheme} />
};
