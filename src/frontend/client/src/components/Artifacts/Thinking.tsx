import { useState, useMemo, memo, useCallback, useEffect, useRef } from 'react';
import { Atom, ChevronDown, Loader2, Check } from 'lucide-react';
import type { MouseEvent, FC } from 'react';
import { useLocalize } from '~/hooks';
import { cn } from '~/utils';

const BUTTON_STYLES = {
  base: 'group mt-3 flex w-fit items-center justify-center rounded-xl bg-surface-tertiary px-3 py-2 text-xs leading-[18px] animate-thinking-appear',
  icon: 'icon-sm ml-1.5 transform-gpu text-text-primary transition-transform duration-200',
} as const;

const CONTENT_STYLES = {
  wrapper: 'relative pl-3 text-text-secondary',
  border:
    'absolute left-0 h-[calc(100%-10px)] border-l-2 border-border-medium dark:border-border-heavy',
  partBorder:
    'absolute left-0 h-[calc(100%)] border-l-2 border-border-medium dark:border-border-heavy',
  text: 'whitespace-pre-wrap leading-[26px]',
} as const;

export const ThinkingContent: FC<{ children: React.ReactNode; isPart?: boolean; isThinking?: boolean }> = memo(
  ({ isPart, isThinking = false, children }) => {
    const formattedContent = useMemo(() => {
      if (typeof children !== 'string') {
        return children;
      }
      
      const lines = children.split('\n');
      
      // 找出最后一个动作行的索引
      let lastActionIndex = -1;
      for (let i = lines.length - 1; i >= 0; i--) {
        const line = lines[i];
        if (
          line.includes('联网搜索') ||
          line.includes('检索知识库') ||
          line.includes('检索数据库') ||
          line.includes('知识库检索') ||
          line.includes('调用工具')
        ) {
          lastActionIndex = i;
          break;
        }
      }

      return lines.map((line, idx) => {
        const isReason =
          line.includes('原因:') ||
          line.includes('原因：') ||
          line.includes('理由:') ||
          line.includes('理由：');
        const hasWebSearch = !isReason && line.includes('联网搜索');
        const hasKnowledgeSearch =
          !isReason &&
          (line.includes('检索知识库') ||
            line.includes('检索数据库') ||
            line.includes('知识库检索'));
        const hasToolCall = !isReason && line.includes('调用工具');
        const isCurrentAction = idx === lastActionIndex && isThinking;

        if (hasWebSearch) {
          const cleanText = line.replace(/^[🔍🔎🔎\s]+/, '').trim();
          return (
            <div 
              key={idx} 
              className={cn(
                "flex items-center gap-2 text-text-primary font-medium my-2 text-sm dark:text-gray-100",
                isCurrentAction && "animate-pulse"
              )}
            >
              {isCurrentAction ? (
                <Loader2 className="h-4 w-4 animate-spin text-blue-500 shrink-0" />
              ) : (
                <Check className="h-4 w-4 text-blue-500 shrink-0" />
              )}
              <span>{cleanText}</span>
            </div>
          );
        }

        if (hasKnowledgeSearch) {
          const cleanText = line.replace(/^[📚\s]+/, '').trim();
          return (
            <div 
              key={idx} 
              className={cn(
                "flex items-center gap-2 text-text-primary font-medium my-2 text-sm dark:text-gray-100",
                isCurrentAction && "animate-pulse"
              )}
            >
              {isCurrentAction ? (
                <Loader2 className="h-4 w-4 animate-spin text-green-500 shrink-0" />
              ) : (
                <Check className="h-4 w-4 text-green-500 shrink-0" />
              )}
              <span>{cleanText}</span>
            </div>
          );
        }

        if (hasToolCall) {
          const cleanText = line.replace(/^[⚙️\s]+/, '').trim();
          return (
            <div 
              key={idx} 
              className={cn(
                "flex items-center gap-2 text-text-primary font-medium my-2 text-sm dark:text-gray-100",
                isCurrentAction && "animate-pulse"
              )}
            >
              {isCurrentAction ? (
                <Loader2 className="h-4 w-4 animate-spin text-purple-500 shrink-0" />
              ) : (
                <Check className="h-4 w-4 text-purple-500 shrink-0" />
              )}
              <span>{cleanText}</span>
            </div>
          );
        }

        let displayText = line;
        let isReasonLine = false;

        if (
          line.includes('查询词:') ||
          line.includes('查询词：') ||
          line.includes('关键词:') ||
          line.includes('关键词：')
        ) {
          displayText = line.replace(/.*(?:查询词|关键词)[：:]\s*/, '').trim();
        } else if (
          line.includes('原因:') ||
          line.includes('原因：') ||
          line.includes('理由:') ||
          line.includes('理由：')
        ) {
          displayText = line.replace(/.*(?:原因|理由)[：:]\s*/, '').trim();
          isReasonLine = true;
        }

        if (!displayText) {
          return <div key={idx} className="h-2" />;
        }

        return (
          <div 
            key={idx} 
            className={cn(
              "leading-[26px] pl-6",
              isReasonLine ? "text-text-tertiary text-xs opacity-80 mt-0.5" : "text-text-secondary"
            )}
          >
            {displayText}
          </div>
        );
      });
    }, [children, isThinking]);

    return (
      <div className={CONTENT_STYLES.wrapper}>
        <div className={isPart === true ? CONTENT_STYLES.partBorder : CONTENT_STYLES.border} />
        <div className={CONTENT_STYLES.text}>{formattedContent}</div>
      </div>
    );
  },
);

export const ThinkingButton = memo(
  ({
    isExpanded,
    onClick,
    label,
  }: {
    isExpanded: boolean;
    onClick: (e: MouseEvent<HTMLButtonElement>) => void;
    label: string;
  }) => (
    <button type="button" onClick={onClick} className={BUTTON_STYLES.base}>
      <Atom size={14} className="mr-1.5 text-text-secondary" />
      {label}
      <ChevronDown className={`${BUTTON_STYLES.icon} ${isExpanded ? 'rotate-180' : ''}`} />
    </button>
  ),
);

const Thinking: React.ElementType = memo(
  ({ children, isThinking = false }: { children: React.ReactNode; isThinking?: boolean }) => {
  const localize = useLocalize();
  const [isExpanded, setIsExpanded] = useState(isThinking);
  const wasThinkingRef = useRef(false);

  const handleClick = useCallback((e: MouseEvent<HTMLButtonElement>) => {
    e.preventDefault();
    setIsExpanded((prev) => !prev);
  }, []);

  const label = useMemo(() => localize('com_ui_thoughts'), [localize]);

  useEffect(() => {
    if (isThinking) {
      wasThinkingRef.current = true;
      setIsExpanded(true);
      return;
    }

    if (wasThinkingRef.current) {
      setIsExpanded(false);
      wasThinkingRef.current = false;
    }
  }, [isThinking]);

  if (children == null) {
    return null;
  }

  return (
    <>
      <div className="mb-5">
        <ThinkingButton isExpanded={isExpanded} onClick={handleClick} label={label} />
      </div>
      <div
        className={cn('grid transition-all duration-300 ease-out', isExpanded && 'mb-8')}
        style={{
          gridTemplateRows: isExpanded ? '1fr' : '0fr',
        }}
      >
        <div className="overflow-hidden">
          <ThinkingContent isPart={true} isThinking={isThinking}>{children}</ThinkingContent>
        </div>
      </div>
    </>
  );
  },
);

ThinkingButton.displayName = 'ThinkingButton';
ThinkingContent.displayName = 'ThinkingContent';
Thinking.displayName = 'Thinking';

export default memo(Thinking);
