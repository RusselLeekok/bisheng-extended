// 嵌iframe、适配移动端(企业接入)
import { useContext, useEffect, useMemo, useState } from "react";
import { useLocation, useParams } from "react-router-dom";
import ChatPanne from "./components/ChatPanne";
import { userContext } from "@/contexts/userContext";
import { AppNumType } from "@/types/app";
import { parseShareTheme } from "@/components/bs-comp/chatComponent/shareTheme";

// assistant workflow flow
export default function ChatPro({ type = AppNumType.SKILL }) {
    const { id: flowId } = useParams()
    const location = useLocation();
    const { user } = useContext(userContext);
    const searchParams = new URLSearchParams(location.search);
    const shareTheme = useMemo(() => parseShareTheme(searchParams.get('theme')), [location.search])

    const [data, setData] = useState<any>(null)
    // c41f9bb3-966e-4ded-9f3f-9077f70bc707
    useEffect(() => {
        // sdk 获取用户
        setData({ id: flowId, chatId: `${flowId.replaceAll('-', '')}_${user.user_id}`, type })
    }, [])

    if (!flowId) return <div>请选择会话</div>
    if (!data) return null

    return <ChatPanne data={data} version="v2" shareTheme={shareTheme} />
};
