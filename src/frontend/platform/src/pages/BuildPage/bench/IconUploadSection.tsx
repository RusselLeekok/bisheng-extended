// src/features/chat-config/components/IconUploadSection.tsx
import Avator from "@/components/bs-ui/input/avator";
import { Label } from "@/components/bs-ui/label";
import { useToast } from "@/components/bs-ui/toast/use-toast";
import { uploadFileWithProgress } from "@/modals/UploadModal/upload";
import Compressor from "compressorjs";
import { Plus } from "lucide-react";
import { useTranslation } from "react-i18next";

const getIconPreviewUrl = (url?: string) => {
    if (!url) return '';
    if (/^(https?:)?\/\//.test(url) && !url.includes('/bisheng/icon/')) {
        return url;
    }
    if (url.startsWith('data:')) {
        return url;
    }
    const baseUrl = __APP_ENV__.BASE_URL === '/' ? '' : (__APP_ENV__.BASE_URL || '').replace(/\/$/, "");
    
    if (url.startsWith('icon/')) {
        return `${baseUrl}/api/v1/upload/icon/preview?path=${encodeURIComponent(url)}`;
    }
    
    const match = url.match(/(icon\/[^?#]+)/);
    if (match) {
        return `${baseUrl}/api/v1/upload/icon/preview?path=${encodeURIComponent(match[1])}`;
    }
    
    if (url.startsWith('/')) {
        return baseUrl && !url.startsWith(baseUrl) ? `${baseUrl}${url}` : url;
    }
    return `${baseUrl}/${url}`;
};

const MaxFileSize = 999 * 1024 * 1024; // 999MB
export const IconUploadSection = ({
    label,
    enabled,
    image,
    onToggle,
    onUpload,
}: {
    label: string;
    enabled: boolean;
    image: string;
    onToggle: (enabled: boolean) => void;
    onUpload: (url: string, relative_path?: string) => void;
}) => {

    const { toast } = useToast();
    const { t } = useTranslation();

    const handleFileChange = async (file: File | null) => {
        if (!file) return onUpload('');

        new Compressor(file, {
            quality: 0.6, // Compression quality (0-1)
            maxWidth: 300,
            maxHeight: 300,
            success(result) {
                // Compressed file (result is a Blob type)
                const compressedFile = new File([result], file.name, { type: result.type });
                uploadFileWithProgress(compressedFile, (progress) => { }, 'icon', '').then(res => {
                    onUpload(res.file_path, res.relative_path)
                });
            },
            error(err) {
                console.error("Compression failed:", err);
                toast({
                    title: t('chat.uploadFailedCheckFormat'),
                    description: err.message,
                    variant: 'error'
                })
            },
        });
    }

    return <div>
        <div className="flex items-center gap-4">
            <Label className="bisheng-label">{label}</Label>
            {/* <Switch checked={enabled} onCheckedChange={onToggle} /> */}
        </div>
        <Avator
            value={image ? getIconPreviewUrl(image) : ''}
            size={MaxFileSize}
            close
            className="mt-3"
            onChange={handleFileChange}
            accept="image/png,image/jpeg"
            imgClassName="size-28 rounded-sm object-cover border"
        >
            <div className="size-28 rounded-sm border flex items-center justify-center">
                <Plus />
            </div>
        </Avator>
    </div>
};