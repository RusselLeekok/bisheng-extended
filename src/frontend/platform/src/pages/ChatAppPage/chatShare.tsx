// 嵌iframe、适配移动端
import { useEffect, useMemo, useState } from "react";
import { useLocation, useParams } from "react-router-dom";
import { generateUUID } from "../../utils";
import ChatPanne from "./components/ChatPanne";
import { AppNumType } from "@/types/app";
import { compactShareTheme, parseShareTheme, ShareTheme } from "@/components/bs-comp/chatComponent/shareTheme";
import { getShareThemeApi, ShareThemeResourceType } from "@/controllers/API/shareTheme";

export default function chatShare({ type = AppNumType.SKILL }) {
    const { id: flowId } = useParams()
    const location = useLocation();
    const searchParams = new URLSearchParams(location.search);
    const libId = searchParams.get('lib')
    const tweak = searchParams.get('tweak')
    const legacyTheme = useMemo(() => parseShareTheme(searchParams.get('theme')), [location.search])
    const resourceType: ShareThemeResourceType = type === AppNumType.FLOW ? 'flow' : 'skill'
    const [shareTheme, setShareTheme] = useState<ShareTheme>({})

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

    const wsUrl = useMemo(() => {
        if (type === AppNumType.FLOW) return `/api/v2/workflow/chat/${flowId}?`

        const params = [];

        if (libId) params.push(`knowledge_id=${libId}`);
        if (tweak) params.push(`tweak=${encodeURIComponent(tweak)}`);

        const paramStr = params.length > 0 ? `${params.join('&')}` : '';

        return `/api/v2/chat/ws/${flowId}?type=L1&${paramStr}`
    }, [flowId, libId, tweak, type])

    const chatId = useMemo(() => generateUUID(32), [flowId])
    const data = useMemo<any>(() => ({ id: flowId, chatId, type }), [flowId, chatId, type])

    if (!flowId) return <div>请选择会话</div>

    return <ChatPanne customWsHost={wsUrl} version="v2" data={data} shareTheme={shareTheme} />
};
