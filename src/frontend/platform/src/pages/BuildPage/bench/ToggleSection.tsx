// src/features/chat-config/components/ToggleSection.tsx
import { Switch } from "@/components/bs-ui/switch";
import { ReactNode } from "react";

export const ToggleSection = ({
    title,
    enabled,
    onToggle,
    children,
    extra,
    disabled = false,
    description
}: {
    title: string;
    enabled: boolean;
    onToggle: (enabled: boolean) => void;
    children: ReactNode;
    extra?: ReactNode; // Optional prop
    disabled?: boolean;
    description?: ReactNode;
}) => (
    <div className="mb-6">
        <div className="flex items-center mb-2">
            <p className={`text-lg font-bold flex items-center ${disabled ? 'text-gray-400' : ''}`}>
                <span>{title}</span>
            </p>
            <div className="flex items-center gap-2 ml-2">

                <Switch checked={enabled} onCheckedChange={onToggle} disabled={disabled} />
                {extra} {/* Render extra content here */}
            </div>
        </div>
        {description && <p className="text-xs text-gray-500 mb-2">{description}</p>}
        {enabled && children}
    </div>
);
