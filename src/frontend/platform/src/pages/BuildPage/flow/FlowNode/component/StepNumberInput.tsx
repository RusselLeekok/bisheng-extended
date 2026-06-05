import { Button } from "@/components/bs-ui/button";
import { Input } from "@/components/bs-ui/input";
import { ChevronDown, ChevronUp } from "lucide-react";

type StepNumberInputProps = {
    value: number;
    min?: number;
    max?: number;
    step?: number;
    className?: string;
    onChange: (value: number) => void;
};

export default function StepNumberInput({
    value,
    min = 1,
    max = Number.MAX_SAFE_INTEGER,
    step = 1,
    className = "",
    onChange,
}: StepNumberInputProps) {
    const normalize = (nextValue: number) => {
        if (!Number.isFinite(nextValue)) return value;
        return Math.min(max, Math.max(min, nextValue));
    };

    const updateValue = (nextValue: number) => {
        onChange(normalize(nextValue));
    };

    const stopPointerEvent = (event) => {
        event.preventDefault();
        event.stopPropagation();
    };

    return (
        <div
            className={`ml-auto flex h-8 w-24 overflow-hidden rounded-md border border-input bg-background ${className}`}
            onPointerDown={(event) => event.stopPropagation()}
        >
            <Input
                type="text"
                inputMode="numeric"
                value={value}
                onChange={(event) => {
                    const inputValue = event.target.value.trim();
                    if (!/^\d*$/.test(inputValue)) return;
                    updateValue(inputValue ? parseInt(inputValue, 10) : min);
                }}
                className="h-8 flex-1 rounded-none border-0 px-2 text-center focus-visible:ring-0"
            />
            <div className="flex w-6 flex-col border-l border-input">
                <Button
                    type="button"
                    variant="ghost"
                    className="h-4 w-6 rounded-none p-0"
                    onPointerDown={stopPointerEvent}
                    onClick={(event) => {
                        event.stopPropagation();
                        updateValue(value + step);
                    }}
                >
                    <ChevronUp size={12} />
                </Button>
                <Button
                    type="button"
                    variant="ghost"
                    className="h-4 w-6 rounded-none p-0"
                    onPointerDown={stopPointerEvent}
                    onClick={(event) => {
                        event.stopPropagation();
                        updateValue(value - step);
                    }}
                >
                    <ChevronDown size={12} />
                </Button>
            </div>
        </div>
    );
}
