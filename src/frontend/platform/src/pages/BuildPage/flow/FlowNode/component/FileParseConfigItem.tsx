import { Label } from "@/components/bs-ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/bs-ui/select";
import { Slider } from "@/components/bs-ui/slider";
import { Switch } from "@/components/bs-ui/switch";
import { useEffect, useState } from "react";
import StepNumberInput from "./StepNumberInput";

const DEFAULT_CONFIG = {
    timeout: 30,
    retry_on_failure: true,
    max_retries: 1,
    retry_interval: 1000,
    error_handling: "none",
};

export default function FileParseConfigItem({ data, onChange }) {
    const [config, setConfig] = useState(() => ({ ...DEFAULT_CONFIG, ...(data.value || {}) }));

    useEffect(() => {
        setConfig({ ...DEFAULT_CONFIG, ...(data.value || {}) });
    }, [data.value]);

    const handleConfigChange = (key: string, value: any) => {
        const updatedConfig = { ...config, [key]: value };
        setConfig(updatedConfig);
        onChange(updatedConfig);
    };

    return (
        <div className="mt-2 flex flex-col gap-3 border-t border-gray-100 pt-3 dark:border-gray-800">
            <div className="flex items-center justify-between h-8">
                <Label className="text-xs font-semibold whitespace-nowrap">超时设置 (秒)</Label>
                <StepNumberInput
                    min={1}
                    max={3600}
                    value={config.timeout}
                    onChange={(value) => handleConfigChange("timeout", value || DEFAULT_CONFIG.timeout)}
                />
            </div>

            <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between h-8">
                    <Label className="text-xs font-semibold">失败时重试</Label>
                    <Switch
                        checked={config.retry_on_failure}
                        onCheckedChange={(checked) => handleConfigChange("retry_on_failure", checked)}
                    />
                </div>

                {config.retry_on_failure && (
                    <div className="mt-1 flex flex-col gap-3 rounded-md border bg-muted/20 p-3">
                        <div className="flex flex-col gap-1.5">
                            <div className="flex justify-between text-xs text-muted-foreground">
                                <span>最大重试次数</span>
                                <span className="font-semibold text-foreground">{config.max_retries} 次</span>
                            </div>
                            <Slider
                                value={[config.max_retries]}
                                min={1}
                                max={10}
                                step={1}
                                onValueChange={(value) => handleConfigChange("max_retries", value[0])}
                            />
                        </div>

                        <div className="flex flex-col gap-1.5">
                            <div className="flex justify-between text-xs text-muted-foreground">
                                <span>重试间隔 (毫秒)</span>
                                <span className="font-semibold text-foreground">{config.retry_interval} ms</span>
                            </div>
                            <Slider
                                value={[config.retry_interval]}
                                min={100}
                                max={10000}
                                step={100}
                                onValueChange={(value) => handleConfigChange("retry_interval", value[0])}
                            />
                        </div>
                    </div>
                )}
            </div>

            <div className="flex items-center justify-between h-8">
                <Label className="text-xs font-semibold">异常处理</Label>
                <Select
                    value={config.error_handling}
                    onValueChange={(value) => handleConfigChange("error_handling", value)}
                >
                    <SelectTrigger className="h-8 w-40">
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        <SelectItem value="none">默认报错中断</SelectItem>
                        <SelectItem value="ignore">静默忽略异常</SelectItem>
                    </SelectContent>
                </Select>
            </div>
        </div>
    );
}
