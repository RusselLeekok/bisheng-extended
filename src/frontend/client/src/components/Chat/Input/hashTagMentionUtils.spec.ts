import {
  findHashTagTrigger,
  removeHashTagTrigger,
} from './hashTagMentionUtils';

describe('hashTagMentionUtils', () => {
  test('finds a hashtag trigger before the cursor', () => {
    expect(findHashTagTrigger('please summarize #contract', 26)).toEqual({
      start: 17,
      end: 26,
      query: 'contract',
    });
  });

  test('normalizes repeated hash input as one trigger', () => {
    expect(findHashTagTrigger('###', 3)).toEqual({
      start: 0,
      end: 3,
      query: '',
    });
  });

  test('does not trigger inside a normal word', () => {
    expect(findHashTagTrigger('abc#contract', 12)).toBeNull();
  });

  test('removes the temporary hashtag token without injecting tag text', () => {
    const trigger = findHashTagTrigger('please summarize #con risk', 21);
    expect(trigger).not.toBeNull();

    const result = removeHashTagTrigger({
      value: 'please summarize #con risk',
      trigger: trigger!,
      maxLength: 100,
    });

    expect(result.value).toBe('please summarize risk');
    expect(result.cursor).toBe(17);
  });

  test('removes repeated hash input completely', () => {
    const trigger = findHashTagTrigger('###', 3);
    expect(trigger).not.toBeNull();

    const result = removeHashTagTrigger({
      value: '###',
      trigger: trigger!,
      maxLength: 100,
    });

    expect(result.value).toBe('');
    expect(result.cursor).toBe(0);
  });
});
