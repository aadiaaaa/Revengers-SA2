'use client';

import type { ReactNode } from 'react';
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';

export interface DomainColumn<T> {
  key: string;
  header: ReactNode;
  className?: string;
  cell: (row: T) => ReactNode;
}

export interface TableWithDialogProps<T> {
  rows: T[];
  getRowId: (row: T) => string | number;
  columns: DomainColumn<T>[];
  loading?: boolean;
  loadingText?: string;
  emptyText?: string;
  maxHeightClassName?: string;
  selectable?: boolean;
  selectedIds?: Set<string | number>;
  onToggleRow?: (id: string | number) => void;
  onToggleAll?: () => void;
  detailTitle?: (row: T) => string;
  detailDescription?: (row: T) => string;
  renderDetail?: (row: T) => ReactNode;
  renderRowActions?: (row: T) => ReactNode;
  footerContent?: ReactNode;
}

/**
 * Domain-adapted shadcn Table + Record Inspection Dialog pattern.
 * Consumes live backend records with zero hardcoded sample rows.
 */
export function TableWithDialog<T>({
  rows,
  getRowId,
  columns,
  loading = false,
  loadingText = 'Loading records...',
  emptyText = 'No records match the current view.',
  maxHeightClassName = 'max-h-[560px]',
  selectable = false,
  selectedIds,
  onToggleRow,
  onToggleAll,
  detailTitle,
  detailDescription,
  renderDetail,
  renderRowActions,
  footerContent,
}: TableWithDialogProps<T>) {
  const hasActionsCol = Boolean(renderDetail || renderRowActions);
  const colSpan = columns.length + (selectable ? 1 : 0) + (hasActionsCol ? 1 : 0);
  const allSelected =
    selectable && rows.length > 0 && selectedIds
      ? rows.every((r) => selectedIds.has(getRowId(r)))
      : false;

  return (
    <div className="gp-card overflow-hidden">
      <Table containerClassName={maxHeightClassName}>
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            {selectable && (
              <TableHead className="w-10">
                <Checkbox
                  aria-label="Select all rows"
                  checked={allSelected}
                  onCheckedChange={() => onToggleAll?.()}
                />
              </TableHead>
            )}
            {columns.map((col) => (
              <TableHead key={col.key} className={col.className}>
                {col.header}
              </TableHead>
            ))}
            {hasActionsCol && <TableHead className="text-right">Actions</TableHead>}
          </TableRow>
        </TableHeader>

        <TableBody>
          {loading ? (
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={colSpan} className="py-10 text-center text-muted-foreground">
                {loadingText}
              </TableCell>
            </TableRow>
          ) : rows.length === 0 ? (
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={colSpan} className="py-10 text-center text-muted-foreground">
                {emptyText}
              </TableCell>
            </TableRow>
          ) : (
            rows.map((row) => {
              const rowId = getRowId(row);
              const isSelected = Boolean(selectedIds?.has(rowId));
              return (
                <TableRow key={rowId} data-state={isSelected ? 'selected' : undefined}>
                  {selectable && (
                    <TableCell>
                      <Checkbox
                        aria-label={`Select row ${rowId}`}
                        checked={isSelected}
                        onCheckedChange={() => onToggleRow?.(rowId)}
                      />
                    </TableCell>
                  )}
                  {columns.map((col) => (
                    <TableCell key={col.key} className={col.className}>
                      {col.cell(row)}
                    </TableCell>
                  ))}
                  {hasActionsCol && (
                    <TableCell className="text-right whitespace-nowrap">
                      <div className="inline-flex items-center justify-end gap-1.5">
                        {renderDetail && (
                          <Dialog>
                            <DialogTrigger asChild>
                              <Button size="sm" variant="outline">
                                View Details
                              </Button>
                            </DialogTrigger>
                            <DialogContent>
                              <DialogHeader>
                                <DialogTitle>
                                  {detailTitle ? detailTitle(row) : 'Record Details'}
                                </DialogTitle>
                                {detailDescription && (
                                  <DialogDescription>{detailDescription(row)}</DialogDescription>
                                )}
                              </DialogHeader>
                              {renderDetail(row)}
                            </DialogContent>
                          </Dialog>
                        )}
                        {renderRowActions?.(row)}
                      </div>
                    </TableCell>
                  )}
                </TableRow>
              );
            })
          )}
        </TableBody>

        {footerContent && (
          <TableFooter>
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={colSpan} className="py-2.5">
                {footerContent}
              </TableCell>
            </TableRow>
          </TableFooter>
        )}
      </Table>
    </div>
  );
}

export default TableWithDialog;
