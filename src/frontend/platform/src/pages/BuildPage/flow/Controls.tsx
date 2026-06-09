import { FileIcon, Lock, Maximize, Unlock, ZoomIn, ZoomOut } from "lucide-react";
import { forwardRef, type Dispatch, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/bs-ui/button";
import { cn } from "@/util/utils";
import {
    Edge,
    Node,
    Panel,
    PanelProps,
    useReactFlow,
} from "@xyflow/react";
import OrganizeLayoutIcon from "./workflow/organize-layout.svg?react";
import { useWorkflowOrganize } from "./workflow/use-workflow-organize";

type ControlsProps = Omit<PanelProps, "children"> & {
    onCreateNote: () => void;
    nodes: Node[];
    edges: Edge[];
    setNodes: Dispatch<SetStateAction<Node[]>>;
    takeSnapshot: () => void;
    isCanvasLocked: boolean;
    onCanvasLockChange: Dispatch<SetStateAction<boolean>>;
};

export const Controls = forwardRef<
    HTMLDivElement,
    ControlsProps
>(({ className, onCreateNote, nodes, edges, setNodes, takeSnapshot, isCanvasLocked, onCanvasLockChange, ...props }) => {
    const { t } = useTranslation('flow');
    const { zoomIn, zoomOut, fitView } = useReactFlow();
    const { handleLayout } = useWorkflowOrganize({ nodes, edges, setNodes, takeSnapshot });
    const canvasLockTitle = t(isCanvasLocked ? 'unlockNodePositions' : 'lockNodePositions');

    return (
        <Panel
            className={cn(
                "flex gap-1 rounded-md bg-background  p-1 text-foreground left-52 selelct-none",
                className,
            )}
            {...props}
        >
            <Button
                variant="ghost"
                size="icon"
                onClick={() => zoomIn({ duration: 300 })}
            >
                <ZoomIn className="size-5" />
            </Button>
            {/* <Button
                className="min-w-20 tabular-nums"
                variant="ghost"
                onClick={() => zoomTo(1, { duration: 300 })}
            >
                {(100 * zoom).toFixed(0)}%
            </Button> */}
            <Button
                variant="ghost"
                size="icon"
                onClick={() => zoomOut({ duration: 300 })}
            >
                <ZoomOut className="size-5" />
            </Button>
            <Button
                variant="ghost"
                size="icon"
                onClick={() => fitView({ duration: 300 })}
            >
                <Maximize className="size-5" />
            </Button>
            {/* 新增：整理节点 */}
            <Button
                variant="ghost"
                size="icon"
                onClick={handleLayout}
                className="tooltip"
                data-tooltip="优化布局 (Ctrl/⌘ + Shift + U)"
            >
                <OrganizeLayoutIcon className="size-5" />
            </Button>
            <Button
                variant="ghost"
                size="icon"
                onClick={() => onCanvasLockChange((locked) => !locked)}
                aria-label={canvasLockTitle}
                aria-pressed={isCanvasLocked}
            >
                {isCanvasLocked ? <Lock className="size-5" /> : <Unlock className="size-5" />}
            </Button>
            <Button
                variant="ghost"
                size="icon"
                onClick={onCreateNote}
            >
                <span>+</span>
                <FileIcon className="size-5 ml-0.5" />
            </Button>
        </Panel>
    );
});

Controls.displayName = "Controls";
