import {
  flexRender,
  getCoreRowModel,
  useReactTable,
} from '@tanstack/react-table';
import { useEffect, useMemo, useState } from 'react';
import {
  Button,
  Input,
  SearchInput,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '~/components/ui';
import { cn } from '~/utils';
import type { KnowledgeDirectory } from './KnowledgeDirectoryColumns';
import { getKnowledgeDirectoryColumns } from './KnowledgeDirectoryColumns';

interface DataTableKnowledgeDirectoryProps {
  data: KnowledgeDirectory[];
  creating?: boolean;
  onCreate: (data: { name: string; description: string }) => Promise<void> | void;
  onDelete: (row: KnowledgeDirectory) => void;
  onRowClick: (row: KnowledgeDirectory) => void;
  onUpdate: (
    row: KnowledgeDirectory,
    data: { name: string; description: string },
  ) => Promise<void> | void;
  updating?: boolean;
}

export default function DataTableKnowledgeDirectory({
  data,
  creating = false,
  onCreate,
  onDelete,
  onRowClick,
  onUpdate,
  updating = false,
}: DataTableKnowledgeDirectoryProps) {
  const [keyword, setKeyword] = useState('');
  const [editingDirectory, setEditingDirectory] = useState<KnowledgeDirectory | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');

  useEffect(() => {
    if (!formOpen) {
      return;
    }

    setName(editingDirectory?.name || '');
    setDescription(editingDirectory?.description || '');
  }, [editingDirectory, formOpen]);

  const columns = useMemo(
    () => getKnowledgeDirectoryColumns(onRowClick, (row) => {
      setEditingDirectory(row);
      setFormOpen(true);
    }, onDelete),
    [onRowClick, onDelete],
  );

  const filteredData = useMemo(() => {
    const value = keyword.trim().toLowerCase();
    if (!value) {
      return data;
    }

    return data.filter((item) => {
      const name = item.name?.toLowerCase() || '';
      const description = item.description?.toLowerCase() || '';
      return name.includes(value) || description.includes(value);
    });
  }, [data, keyword]);

  const table = useReactTable({
    data: filteredData,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  const closeForm = () => {
    setFormOpen(false);
    setEditingDirectory(null);
    setName('');
    setDescription('');
  };

  const submitForm = async () => {
    const payload = { name: name.trim(), description: description.trim() };
    if (!payload.name) {
      return;
    }

    try {
      if (editingDirectory) {
        await onUpdate(editingDirectory, payload);
      } else {
        await onCreate(payload);
      }
      closeForm();
    } catch (error) {
      console.error('submit knowledge directory failed:', error);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {formOpen && (
        <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/40">
          <div className="w-[480px] rounded-lg bg-background p-6 text-text-primary shadow-2xl">
            <div className="mb-5 text-base font-semibold">
              {editingDirectory ? '编辑知识库' : '创建知识库'}
            </div>
            <div className="space-y-4 py-2">
              <Input
                placeholder="知识库名称"
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
              <Input
                placeholder="知识库简介"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
              />
            </div>
            <div className="mt-6 flex justify-end gap-2">
              <Button variant="outline" onClick={closeForm}>
                取消
              </Button>
              <Button disabled={creating || updating || !name.trim()} onClick={submitForm}>
                确定
              </Button>
            </div>
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 pb-6 pr-3 pt-7">
        <div className="rounded-md bg-blue-600 px-4 py-2 text-sm font-semibold text-white">
          我的知识库
        </div>
        <div className="flex w-full flex-wrap items-center justify-end gap-3 sm:w-auto">
          <SearchInput
            className="w-full sm:w-64"
            inputClassName="h-9 rounded-md bg-white"
            iconClassName="h-4 w-4 top-2.5 text-text-secondary"
            placeholder="知识库或文件名称"
            value={keyword}
            onChange={(event) => setKeyword(event.target.value)}
          />
          <Button
            className="h-9 bg-blue-600 px-6 text-white hover:bg-blue-700"
            onClick={() => {
              setEditingDirectory(null);
              setFormOpen(true);
            }}
          >
            创建
          </Button>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-auto">
        <Table className="w-full min-w-[640px] border-separate border-spacing-y-1">
          <TableHeader>
            {table.getHeaderGroups().map((headerGroup) => (
              <TableRow key={headerGroup.id} className="border-none hover:bg-transparent">
                {headerGroup.headers.map((header) => (
                  <TableHead
                    key={header.id}
                    className={cn(
                      'h-9 whitespace-nowrap px-4 text-left text-sm font-medium text-[#52647a]',
                      header.id === 'name' && 'w-[44%]',
                      header.id === 'update_time' && 'w-[32%]',
                      header.id === 'operate' && 'w-[140px] text-right',
                    )}
                  >
                    {header.isPlaceholder
                      ? null
                      : flexRender(header.column.columnDef.header, header.getContext())}
                  </TableHead>
                ))}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {table.getRowModel().rows.length ? (
              table.getRowModel().rows.map((row, index) => (
                <TableRow
                  key={row.id}
                  className={cn(
                    'h-[68px] cursor-pointer border-none transition-colors hover:bg-blue-50',
                    index % 2 === 0 ? 'bg-[#f6f7fa]' : 'bg-[#eef4ff]',
                  )}
                  onClick={() => onRowClick(row.original)}
                >
                  {row.getVisibleCells().map((cell) => (
                    <TableCell
                      key={cell.id}
                      className={cn(
                        'px-4 py-3 text-sm text-text-primary first:rounded-l-md last:rounded-r-md',
                        cell.column.id === 'operate' && 'text-right',
                      )}
                    >
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </TableCell>
                  ))}
                </TableRow>
              ))
            ) : (
              <TableRow>
                <TableCell colSpan={columns.length} className="h-24 text-center">
                  暂无数据
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </div>

      <div className="flex items-center justify-between pt-5 text-sm text-[#52647a]">
        <span>知识库集合</span>
        <div className="flex items-center gap-4">
          <span className="text-text-secondary">‹</span>
          <span className="rounded-md border border-border-light px-3 py-2 text-text-primary">1</span>
          <span className="text-text-secondary">›</span>
        </div>
      </div>
    </div>
  );
}

