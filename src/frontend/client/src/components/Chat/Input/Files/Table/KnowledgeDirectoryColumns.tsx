import type { ColumnDef } from '@tanstack/react-table';
import { BookOpen, PenLine, TrashIcon } from 'lucide-react';
import { Button } from '~/components/ui';

export type KnowledgeDirectory = {
  id: string;
  name?: string;
  description?: string;
  model?: string;
  update_time?: string;
  updatedAt?: string;
};

const formatKnowledgeDate = (value?: string) => {
  if (!value) {
    return '-';
  }

  return value.replace('T', ' ');
};

export const getKnowledgeDirectoryColumns = (
  handleOpen: (row: KnowledgeDirectory) => void,
  handleEdit: (row: KnowledgeDirectory) => void,
  handleDelete: (row: KnowledgeDirectory) => void,
): ColumnDef<KnowledgeDirectory>[] => [
  {
    accessorKey: 'name',
    header: () => '知识库简介',
    cell: ({ row }) => (
      <button
        type="button"
        className="flex w-full items-center gap-3 text-left"
        onClick={() => handleOpen(row.original)}
      >
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-600">
          <BookOpen className="h-6 w-6 fill-blue-600 stroke-blue-600" />
        </span>
        <span className="min-w-0">
          <span className="block truncate text-sm font-semibold text-text-primary">
            {row.original.name || '我的知识库'}
          </span>
          <span className="mt-1 block truncate text-xs text-text-secondary">
            {row.original.description || '当前问答与个人文件相关的问题时，参考此知识库'}
          </span>
        </span>
      </button>
    ),
  },
  {
    accessorKey: 'update_time',
    header: () => '更新时间',
    cell: ({ row }) => formatKnowledgeDate(row.original.update_time || row.original.updatedAt),
  },
  {
    accessorKey: 'operate',
    header: () => '操作',
    cell: ({ row }) => (
      <div className="flex items-center justify-end gap-2">
        <Button
          variant="ghost"
          size="sm"
          className="h-8 px-2 text-text-secondary"
          onClick={(event) => {
            event.stopPropagation();
            handleEdit(row.original);
          }}
        >
          <PenLine className="h-4 w-4" />
        </Button>
        <Button
          variant="ghost"
          size="sm"
          className="h-8 px-2 text-red-600"
          onClick={(event) => {
            event.stopPropagation();
            handleDelete(row.original);
          }}
        >
          <TrashIcon className="h-4 w-4" />
        </Button>
      </div>
    ),
  },
];
