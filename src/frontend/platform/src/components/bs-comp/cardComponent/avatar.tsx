import { AssistantIcon, FlowIcon, SkillIcon } from "@/components/bs-icons";
import { AppNumType } from "@/types/app";
import { cn } from "@/utils";
import { useMemo } from "react";

const gradients = [
    'bg-amber-500',
    'bg-orange-600',
    'bg-teal-500',
    'bg-purple-600',
    'bg-blue-700'
]

export const getAvatorUrl = (url?: string) => {
    if (!url || url === '/' || url.trim() === '') return '';
    if (url.includes('/api/v1/upload/icon/preview')) {
        return url;
    }
    if (/^(https?:)?\/\//.test(url) && !url.includes('/bisheng/icon/') && !url.includes('/bisheng/workflow/')) {
        return url;
    }
    if (url.startsWith('data:')) {
        return url;
    }
    const baseUrl = __APP_ENV__.BASE_URL === '/' ? '' : (__APP_ENV__.BASE_URL || '').replace(/\/$/, "");
    
    if (url.startsWith('icon/') || url.startsWith('workflow/')) {
        return `${baseUrl}/api/v1/upload/icon/preview?path=${encodeURIComponent(url)}`;
    }
    
    const match = url.match(/((?:icon|workflow)\/[^?#]+)/);
    if (match) {
        return `${baseUrl}/api/v1/upload/icon/preview?path=${encodeURIComponent(match[1])}`;
    }
    
    if (url.startsWith('/')) {
        return baseUrl && !url.startsWith(baseUrl) ? `${baseUrl}${url}` : url;
    }
    return `${baseUrl}/${url}`;
};

export default function AppAvator({ id = 1, flowType = '', url = '', className = '' }) {

    const color = useMemo(() => {
        const str = (id + '').substring(0, 4)
        let hex = '';
        for (let i = 0; i < str.length; i++) {
            hex += str.charCodeAt(i).toString(16);
        }
        const num = parseInt(hex, 16) || 0;
        return gradients[parseInt(num + '', 16) % gradients.length]
    }, [id])

    const avatarUrl = useMemo(() => getAvatorUrl(url), [url]);

    if (avatarUrl) return <img src={avatarUrl} className={cn(`w-6 h-6 rounded-sm object-cover`, className)} />

    const flowIcons = {
        [AppNumType.SKILL]: <SkillIcon className="" />,
        [AppNumType.ASSISTANT]: <AssistantIcon className="" />,
        [AppNumType.FLOW]: <FlowIcon className="" />
    }

    return <div className={cn(`size-6 min-w-6 p-0.5 rounded-sm flex justify-center items-center`, color, className)}>
        {flowIcons[flowType] || <FlowIcon className="" />}
    </div>
};
