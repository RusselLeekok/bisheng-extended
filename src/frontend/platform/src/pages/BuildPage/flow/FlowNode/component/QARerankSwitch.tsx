import { Switch } from '@/components/bs-ui/switch';
import {
    Tooltip,
    TooltipContent,
    TooltipProvider,
    TooltipTrigger
} from '@/components/bs-ui/tooltip';
import { ModelSelect } from '@/pages/ModelPage/manage/tabs/WorkbenchModel';
import { useModel } from '@/pages/ModelPage/manage';
import { WorkflowNodeParam } from '@/types/flow';
import { HelpCircle } from 'lucide-react';
import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

interface QARerankSwitchProps {
    data: WorkflowNodeParam;
    onChange: (value: any) => void;
    onValidate?: (validate: () => string | false) => void;
    i18nPrefix?: string;
}

const QARerankSwitch: React.FC<QARerankSwitchProps> = ({ data, onChange, onValidate, i18nPrefix }) => {
    const { t } = useTranslation('flow');
    const { rerank } = useModel();
    const [rerankEnabled, setRerankEnabled] = useState(data.value?.rerank_flag ?? false);
    const [selectedRerankModel, setSelectedRerankModel] = useState(data.value?.rerank_model || '');

    useEffect(() => {
        if (rerankEnabled) {
            onValidate?.(() => {
                if (!selectedRerankModel) {
                    return t('rerankModelCannotBeEmpty');
                }
                return false;
            });
        } else {
            onValidate?.(() => false);
        }
        return () => onValidate?.(() => false);
    }, [rerankEnabled, selectedRerankModel, onValidate, t]);

    useEffect(() => {
        onChange({
            rerank_flag: rerankEnabled,
            rerank_model: rerankEnabled ? selectedRerankModel : '',
        });
    }, [rerankEnabled, selectedRerankModel]);

    return (
        <div className="node-item mb-4 space-y-2" data-key={data.key}>
            <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                    <span className="text-sm font-medium text-gray-500">{t(`${i18nPrefix}label`)}</span>
                    {data.help && (
                        <TooltipProvider>
                            <Tooltip>
                                <TooltipTrigger asChild>
                                    <HelpCircle className="h-4 w-4 text-gray-400 cursor-pointer" />
                                </TooltipTrigger>
                                <TooltipContent>
                                    <p className="max-w-xs">{t(`${i18nPrefix}help`)}</p>
                                </TooltipContent>
                            </Tooltip>
                        </TooltipProvider>
                    )}
                </div>
                <Switch checked={rerankEnabled} onCheckedChange={setRerankEnabled} />
            </div>
            {rerankEnabled && (
                <ModelSelect
                    close
                    label=""
                    placeholder={t('selectRerankModel')}
                    value={selectedRerankModel}
                    options={rerank}
                    onChange={(val) => setSelectedRerankModel(val)}
                />
            )}
        </div>
    );
};

export default QARerankSwitch;
