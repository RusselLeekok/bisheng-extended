export type HashTagTrigger = {
  start: number;
  end: number;
  query: string;
};

const TAG_STOP_CHARS = '\\s#，。！？；：、,.!?;:()（）\\[\\]{}"\'`<>《》';
const TAG_BODY = `[^${TAG_STOP_CHARS}]*`;

export const PERSONAL_KB_PREFIX = 'personal_knowledge_';

export const isPersonalKnowledgeItem = (id: string | number) =>
  String(id).startsWith(PERSONAL_KB_PREFIX);

export const getRawKnowledgeId = (id: string | number) =>
  isPersonalKnowledgeItem(id) ? String(id).replace(PERSONAL_KB_PREFIX, '') : String(id);

export const findHashTagTrigger = (
  value: string,
  cursorPosition: number | null | undefined,
): HashTagTrigger | null => {
  if (typeof cursorPosition !== 'number' || cursorPosition < 0) {
    return null;
  }

  const beforeCursor = value.slice(0, cursorPosition);
  const match = beforeCursor.match(new RegExp(`(^|\\s)(#+)(${TAG_BODY})$`, 'u'));
  if (!match) {
    return null;
  }

  const hashRun = match[2] ?? '#';
  const query = match[3] ?? '';
  const start = beforeCursor.length - query.length - hashRun.length;
  return {
    start,
    end: cursorPosition,
    query,
  };
};

export const removeHashTagTrigger = ({
  value,
  trigger,
  maxLength,
}: {
  value: string;
  trigger: HashTagTrigger;
  maxLength: number;
}) => {
  const prefix = value.slice(0, trigger.start);
  const suffix = value.slice(trigger.end);
  const shouldTrimSuffixSpace = prefix.length === 0 || /\s$/.test(prefix);
  const nextSuffix = shouldTrimSuffixSpace ? suffix.replace(/^\s/, '') : suffix;
  const nextValue = `${prefix}${nextSuffix}`.replace(/\s{2,}/g, ' ').slice(0, maxLength);

  return {
    value: nextValue,
    cursor: Math.min(prefix.length, nextValue.length),
  };
};
