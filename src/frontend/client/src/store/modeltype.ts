import { atomWithLocalStorage } from '~/store/utils';
import { atom } from 'recoil';

export type SelectedOrgKb = {
  id: string | number;
  name: string;
};

export type SelectedKnowledgeTag = {
  tagId: string | number;
  name: string;
  knowledgeId: string | number;
};
const modelType = atomWithLocalStorage('modelType', '');
const searchType = atomWithLocalStorage('searchType', '');
const netSearch = atomWithLocalStorage('netSearch', false);
const isSearch = atomWithLocalStorage('isSearch', false);

const chatModel = atomWithLocalStorage('chatModel', { id: 0, name: '' });
const enableThinking = atomWithLocalStorage('enableThinking', false);

const selectedOrgKbs = atom<SelectedOrgKb[]>({
  key: 'selectedOrgKbs',
  default: []
});

const selectedTags = atom<SelectedKnowledgeTag[]>({
  key: 'selectedTags',
  default: []
});

const chatId = atom({
  key: 'chatId',
  default: ''
});

const enableOrgKb = atom<boolean>({
  key: 'enableOrgKb',
  default: false
});

const chatStatesMap = atom<Record<string, any>>({
  key: 'chatStatesMap',
  default: {}
});

export default {
  modelType,
  searchType,
  netSearch,
  isSearch,
  chatModel,
  enableThinking,
  selectedOrgKbs,
  selectedTags,
  enableOrgKb,
  chatId,
  chatStatesMap,
};
