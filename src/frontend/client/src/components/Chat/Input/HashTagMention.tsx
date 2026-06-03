import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Hash, Loader2, Tag, X } from 'lucide-react';
import { useRecoilState } from 'recoil';
import { getKnowledgeTags } from '~/api/linsight';
import store from '~/store';
import type { SelectedKnowledgeTag } from '~/store/modeltype';
import { cn } from '~/utils';
import {
  findHashTagTrigger,
  getRawKnowledgeId,
  removeHashTagTrigger,
  type HashTagTrigger,
} from './hashTagMentionUtils';

type SelectedKnowledge = {
  id: string | number;
  name: string;
};

export type KnowledgeTagMentionOption = {
  tagId: string | number;
  name: string;
  knowledgeId: string;
  knowledgeName: string;
  scope?: string;
};

type HashTagMentionProps = {
  disabled?: boolean;
  isKnowledgeOn: boolean;
  maxLength: number;
  selectedKnowledge: SelectedKnowledge[];
  textAreaRef: React.MutableRefObject<HTMLTextAreaElement | null>;
  onTextChange: (value: string) => void;
};

type PopoverRect = {
  top: number;
  left: number;
  width: number;
};

const normalizeTagsPayload = (response: any) => {
  const payload = response?.data ?? response;
  const data = payload?.data ?? payload?.items ?? payload?.list ?? payload?.records ?? payload;
  return Array.isArray(data) ? data : [];
};

const getTagName = (tag: any) =>
  String(tag?.name ?? tag?.tag_name ?? tag?.tagName ?? tag?.label ?? tag?.value ?? '').trim();

const isSameSelectedTag = (
  tag: SelectedKnowledgeTag,
  option: Pick<KnowledgeTagMentionOption, 'tagId' | 'knowledgeId'>,
) => String(tag.tagId) === String(option.tagId) && String(tag.knowledgeId) === String(option.knowledgeId);

export default function HashTagMention({
  disabled,
  isKnowledgeOn,
  maxLength,
  selectedKnowledge,
  textAreaRef,
  onTextChange,
}: HashTagMentionProps) {
  const queryClient = useQueryClient();
  const [selectedTags, setSelectedTags] = useRecoilState(store.selectedTags);
  const activeKnowledge = useMemo(
    () => (isKnowledgeOn ? selectedKnowledge : []),
    [isKnowledgeOn, selectedKnowledge],
  );
  const [textareaElement, setTextareaElement] = useState<HTMLTextAreaElement | null>(null);
  const [trigger, setTrigger] = useState<HashTagTrigger | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [popoverRect, setPopoverRect] = useState<PopoverRect | null>(null);
  const lastTriggerRef = useRef<HashTagTrigger | null>(null);
  const didRefetchForOpenRef = useRef(false);

  const activeKnowledgeIds = useMemo(
    () => new Set(activeKnowledge.map((item) => getRawKnowledgeId(item.id))),
    [activeKnowledge],
  );

  const visibleSelectedTags = useMemo(
    () => selectedTags.filter((tag) => activeKnowledgeIds.has(String(tag.knowledgeId))),
    [activeKnowledgeIds, selectedTags],
  );

  const knowledgeKey = useMemo(
    () => activeKnowledge.map((item) => String(item.id)).join('|'),
    [activeKnowledge],
  );

  const { data: options = [], isFetching, isStale, refetch } = useQuery<KnowledgeTagMentionOption[]>({
    queryKey: ['KnowledgeTagMention', knowledgeKey],
    enabled: !disabled && activeKnowledge.length > 0,
    queryFn: async () => {
      const results = await Promise.all(
        activeKnowledge.map(async (knowledge) => {
          const knowledgeId = getRawKnowledgeId(knowledge.id);
          const tags = normalizeTagsPayload(await getKnowledgeTags(knowledgeId));
          return tags.map((tag: any) => {
            const name = getTagName(tag);
            return {
              tagId: tag?.id ?? tag?.tag_id ?? tag?.tagId ?? `${knowledgeId}-${name}`,
              name,
              knowledgeId,
              knowledgeName: knowledge.name,
              scope: tag?.scope,
            };
          });
        }),
      );
      return results.flat().filter((item) => item.name);
    },
    staleTime: 60_000,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });

  const matches = useMemo(() => {
    const query = trigger?.query.trim().toLowerCase() ?? '';
    const unselectedOptions = options.filter(
      (option) => !selectedTags.some((tag) => isSameSelectedTag(tag, option)),
    );
    if (!query) {
      return unselectedOptions;
    }
    return unselectedOptions.filter((option) => option.name.toLowerCase().includes(query));
  }, [options, selectedTags, trigger?.query]);

  const updatePopoverRect = useCallback(() => {
    const textarea = textAreaRef.current;
    if (!textarea) {
      setPopoverRect(null);
      return;
    }

    const shell = textarea.closest('[data-chat-input-shell="true"]') as HTMLElement | null;
    const rect = (shell ?? textarea).getBoundingClientRect();
    setPopoverRect({
      top: Math.max(8, rect.top - 8),
      left: rect.left + 12,
      width: Math.max(240, rect.width - 24),
    });
  }, [textAreaRef]);

  const syncTriggerFromTextarea = useCallback(() => {
    const textarea = textAreaRef.current;
    if (!textarea || disabled) {
      setTrigger(null);
      setPopoverRect(null);
      return;
    }

    const nextTrigger = findHashTagTrigger(textarea.value, textarea.selectionStart);
    const lastTrigger = lastTriggerRef.current;
    const isTriggerChanged =
      (!nextTrigger && lastTrigger) ||
      (nextTrigger && !lastTrigger) ||
      (nextTrigger && lastTrigger && (
        nextTrigger.start !== lastTrigger.start ||
        nextTrigger.query !== lastTrigger.query
      ));

    if (isTriggerChanged) {
      setTrigger(nextTrigger);
      setActiveIndex(0);
      lastTriggerRef.current = nextTrigger;
    }

    if (nextTrigger) {
      updatePopoverRect();
    } else {
      setPopoverRect(null);
    }
  }, [disabled, textAreaRef, updatePopoverRect]);

  useEffect(() => {
    let frame = 0;
    const captureTextarea = () => {
      const nextElement = textAreaRef.current;
      setTextareaElement((prev) => (prev === nextElement ? prev : nextElement));
      if (!nextElement) {
        frame = window.requestAnimationFrame(captureTextarea);
      }
    };

    captureTextarea();
    return () => {
      if (frame) {
        window.cancelAnimationFrame(frame);
      }
    };
  }, [textAreaRef]);

  useEffect(() => {
    syncTriggerFromTextarea();
  }, [syncTriggerFromTextarea]);

  useEffect(() => {
    if (!textareaElement) {
      return undefined;
    }

    const handleChange = () => syncTriggerFromTextarea();
    textareaElement.addEventListener('input', handleChange);
    textareaElement.addEventListener('keyup', handleChange);
    textareaElement.addEventListener('click', handleChange);
    textareaElement.addEventListener('compositionend', handleChange);
    window.addEventListener('resize', updatePopoverRect);
    window.addEventListener('scroll', updatePopoverRect, true);

    return () => {
      textareaElement.removeEventListener('input', handleChange);
      textareaElement.removeEventListener('keyup', handleChange);
      textareaElement.removeEventListener('click', handleChange);
      textareaElement.removeEventListener('compositionend', handleChange);
      window.removeEventListener('resize', updatePopoverRect);
      window.removeEventListener('scroll', updatePopoverRect, true);
    };
  }, [syncTriggerFromTextarea, textareaElement, updatePopoverRect]);

  const updateTextarea = (value: string, cursor?: number) => {
    const textarea = textAreaRef.current;
    if (!textarea) {
      return;
    }

    textarea.value = value;
    if (typeof cursor === 'number') {
      textarea.setSelectionRange(cursor, cursor);
    }
    onTextChange(value);
    setTimeout(() => textarea.focus(), 0);
    syncTriggerFromTextarea();
  };

  const clearTriggerText = useCallback(() => {
    if (!trigger) {
      return;
    }
    const textarea = textAreaRef.current;
    if (!textarea) {
      return;
    }

    const next = removeHashTagTrigger({
      value: textarea.value,
      trigger,
      maxLength,
    });
    updateTextarea(next.value, next.cursor);
  }, [maxLength, textAreaRef, trigger]);

  const handleSelect = useCallback((option: KnowledgeTagMentionOption) => {
    setSelectedTags((prev) => {
      if (prev.some((tag) => isSameSelectedTag(tag, option))) {
        return prev;
      }
      return [
        ...prev,
        {
          tagId: option.tagId,
          name: option.name,
          knowledgeId: option.knowledgeId,
        },
      ];
    });
    clearTriggerText();
    setTrigger(null);
    setPopoverRect(null);
  }, [clearTriggerText, setSelectedTags]);

  const handleRemove = (tagToRemove: SelectedKnowledgeTag) => {
    setSelectedTags((prev) =>
      prev.filter((tag) => !isSameSelectedTag(tag, {
        tagId: tagToRemove.tagId,
        knowledgeId: String(tagToRemove.knowledgeId),
      })),
    );
  };

  const showPopover = !!trigger && !disabled;
  const showEmptyKnowledge = showPopover && activeKnowledge.length === 0;
  const showResults = showPopover && activeKnowledge.length > 0;

  useEffect(() => {
    if (!showPopover) {
      didRefetchForOpenRef.current = false;
      return;
    }
    if (showResults && isStale && !didRefetchForOpenRef.current) {
      didRefetchForOpenRef.current = true;
      refetch();
    }
  }, [isStale, refetch, showPopover, showResults]);

  useEffect(() => {
    const refreshTagQueries = () => {
      queryClient.invalidateQueries({ queryKey: ['KnowledgeTagMention'] });
      if (!disabled && activeKnowledge.length > 0) {
        refetch();
      }
    };

    const handlePayload = (payload: any) => {
      if (
        payload?.type === 'knowledge-list:changed' ||
        payload?.type === 'knowledge-tags:changed' ||
        payload?.type === 'knowledge-tag:changed'
      ) {
        const payloadKnowledgeId = payload?.knowledgeId ? getRawKnowledgeId(payload.knowledgeId) : '';
        if (payloadKnowledgeId && !activeKnowledgeIds.has(payloadKnowledgeId)) {
          return;
        }
        refreshTagQueries();
      }
    };

    const handleMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) {
        return;
      }
      handlePayload(event.data);
    };

    const handleStorage = (event: StorageEvent) => {
      if (!event.newValue) {
        return;
      }
      if (!['knowledge-list:changed', 'knowledge-tags:changed', 'knowledge-tag:changed'].includes(event.key || '')) {
        return;
      }
      try {
        handlePayload(JSON.parse(event.newValue));
      } catch (error) {
        refreshTagQueries();
      }
    };

    const handleCustomEvent = (event: Event) => {
      handlePayload((event as CustomEvent).detail);
    };

    window.addEventListener('message', handleMessage);
    window.addEventListener('storage', handleStorage);
    window.addEventListener('knowledge-list:changed', handleCustomEvent);
    window.addEventListener('knowledge-tags:changed', handleCustomEvent);
    window.addEventListener('knowledge-tag:changed', handleCustomEvent);

    return () => {
      window.removeEventListener('message', handleMessage);
      window.removeEventListener('storage', handleStorage);
      window.removeEventListener('knowledge-list:changed', handleCustomEvent);
      window.removeEventListener('knowledge-tags:changed', handleCustomEvent);
      window.removeEventListener('knowledge-tag:changed', handleCustomEvent);
    };
  }, [activeKnowledge.length, activeKnowledgeIds, disabled, queryClient, refetch]);

  useEffect(() => {
    if (!showResults || !textareaElement) {
      return undefined;
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (!trigger) {
        return;
      }

      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        setTrigger(null);
        setPopoverRect(null);
      } else if (event.key === 'ArrowDown') {
        event.preventDefault();
        event.stopPropagation();
        setActiveIndex((prev) => (matches.length ? (prev + 1) % matches.length : 0));
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        event.stopPropagation();
        setActiveIndex((prev) => (matches.length ? (prev - 1 + matches.length) % matches.length : 0));
      } else if (event.key === 'Enter' || event.key === 'Tab') {
        const activeOption = matches[activeIndex];
        if (activeOption) {
          event.preventDefault();
          event.stopPropagation();
          handleSelect(activeOption);
        }
      }
    };

    textareaElement.addEventListener('keydown', handleKeyDown);
    return () => textareaElement.removeEventListener('keydown', handleKeyDown);
  }, [activeIndex, handleSelect, matches, showResults, textareaElement, trigger]);

  const popover = showPopover && popoverRect
    ? createPortal(
      <div
        className="fixed z-[1000] max-h-72 -translate-y-full overflow-y-auto rounded-2xl border border-slate-200 bg-white p-1.5 shadow-lg dark:border-gray-700 dark:bg-gray-800"
        style={{
          top: popoverRect.top,
          left: popoverRect.left,
          width: popoverRect.width,
        }}
      >
        {showEmptyKnowledge && (
          <div className="flex h-10 items-center gap-2 px-3 text-sm text-slate-500">
            <Hash size={16} />
            <span>请先选择知识库</span>
          </div>
        )}
        {showResults && isFetching && options.length === 0 && (
          <div className="flex h-10 items-center gap-2 px-3 text-sm text-slate-500">
            <Loader2 size={16} className="animate-spin" />
            <span>正在加载标签</span>
          </div>
        )}
        {showResults && (!isFetching || options.length > 0) && matches.length === 0 && (
          <div className="flex h-10 items-center gap-2 px-3 text-sm text-slate-500">
            <Tag size={16} />
            <span>没有匹配标签</span>
          </div>
        )}
        {showResults &&
          (!isFetching || options.length > 0) &&
          matches.slice(0, 8).map((option, index) => (
            <button
              key={`${option.knowledgeId}-${option.tagId}`}
              type="button"
              className={cn(
                'flex h-10 w-full items-center gap-2 rounded-xl px-3 text-left text-sm transition-colors',
                index === activeIndex ? 'bg-slate-100 dark:bg-gray-700' : 'hover:bg-slate-50 dark:hover:bg-gray-700',
              )}
              onMouseEnter={() => setActiveIndex(index)}
              onMouseDown={(event) => {
                event.preventDefault();
                handleSelect(option);
              }}
            >
              <Tag size={16} className="shrink-0 text-blue-600" />
              <span className="min-w-0 flex-1 truncate font-medium text-slate-900 dark:text-slate-100">
                #{option.name}
              </span>
              <span className="max-w-[45%] truncate text-xs text-slate-400">
                {option.knowledgeName}
              </span>
            </button>
          ))}
      </div>,
      document.body,
    )
    : null;

  if (!showPopover && visibleSelectedTags.length === 0) {
    return null;
  }

  return (
    <>
      {popover}
      {visibleSelectedTags.length > 0 && (
        <div className="mx-3 mt-2 flex max-h-16 flex-wrap gap-2 overflow-y-auto">
          {visibleSelectedTags.map((tag) => (
            <span
              key={`${tag.knowledgeId}-${tag.tagId}`}
              className="inline-flex max-w-[180px] items-center gap-1 rounded-full border border-blue-200 bg-blue-50 px-2 py-1 text-xs font-medium text-blue-600"
            >
              <Tag size={13} className="shrink-0" />
              <span className="truncate">#{tag.name}</span>
              <button
                type="button"
                className="ml-0.5 rounded-full p-0.5 hover:bg-blue-100"
                onClick={() => handleRemove(tag)}
                aria-label={`移除 #${tag.name}`}
              >
                <X size={12} />
              </button>
            </span>
          ))}
        </div>
      )}
    </>
  );
}
