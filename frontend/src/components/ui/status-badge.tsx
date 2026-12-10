import * as React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  ScanSearch,
  Send,
  XCircle,
} from 'lucide-react';
import { cn } from '@/lib/utils';

export type StatusVariant =
  | 'pending'
  | 'failed'
  | 'success'
  | 'in_progress'
  | 'in_review'
  | 'expired'
  | 'submitted';

export type LegacyTone = 'pass' | 'warn' | 'fail' | 'neutral' | 'info';

export interface StatusVariantConfig {
  label: string;
  className: string;
  Icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
}

export const STATUS_VARIANT_CONFIG: Record<StatusVariant, StatusVariantConfig> = {
  pending: {
    label: 'Pending',
    className: 'bg-[#FFF7E8] text-[#D99A42] dark:bg-[#D99A42]/15 dark:text-[#F3B963]',
    Icon: AlertTriangle,
  },
  failed: {
    label: 'Failed',
    className: 'bg-[#FFF0F0] text-[#D16F6F] dark:bg-[#D16F6F]/15 dark:text-[#F28E8E]',
    Icon: XCircle,
  },
  success: {
    label: 'Success',
    className: 'bg-[#E9FAF2] text-[#51A978] dark:bg-[#51A978]/15 dark:text-[#6EE7A0]',
    Icon: CheckCircle2,
  },
  in_progress: {
    label: 'In Progress',
    className: 'bg-[#E8F5FF] text-[#268BD2] dark:bg-[#268BD2]/15 dark:text-[#60B5F2]',
    Icon: Loader2,
  },
  in_review: {
    label: 'In Review',
    className: 'bg-[#FFFBE5] text-[#D6A936] dark:bg-[#D6A936]/15 dark:text-[#F2CB57]',
    Icon: ScanSearch,
  },
  expired: {
    label: 'Expired',
    className: 'bg-[#F1F1F1] text-[#858585] dark:bg-[#858585]/20 dark:text-[#A3A3A3]',
    Icon: Clock,
  },
  submitted: {
    label: 'Submitted',
    className: 'bg-[#F2ECFF] text-[#7950D8] dark:bg-[#7950D8]/20 dark:text-[#B494F6]',
    Icon: Send,
  },
};

/**
 * Maps real backend status strings (or legacy tones) cleanly to the seven
 * canonical visual variants without changing any underlying backend values.
 */
export function mapStatusVariant(
  rawStatus?: string | null,
  fallbackTone?: LegacyTone,
): StatusVariant {
  const s = (rawStatus ?? '').trim().toLowerCase().replace(/[\s-]+/g, '_');

  if (
    s === 'submitted' ||
    s === 'sent'
  ) {
    return 'submitted';
  }
  if (
    s === 'expired' ||
    s === 'inactive' ||
    s === 'retired' ||
    s === 'archived' ||
    s === 'unassigned' ||
    s === 'not_started' ||
    s === 'no_runs' ||
    s === 'offline' ||
    s === 'none'
  ) {
    return 'expired';
  }
  if (
    s === 'in_review' ||
    s === 'review' ||
    s === 'merkle_registered' ||
    s === 'under_review' ||
    s === 'verification_pending'
  ) {
    return 'in_review';
  }
  if (
    s === 'in_progress' ||
    s === 'running' ||
    s === 'generating' ||
    s === 'generated' ||
    s === 'awaiting_quorum' ||
    s === 'quorum_in_progress' ||
    s === 'syncing'
  ) {
    return 'in_progress';
  }
  if (
    s === 'pending' ||
    s === 'awaiting_authorization' ||
    s === 'upcoming' ||
    s === 'draft' ||
    s === 'locked' ||
    s === 'assigned' ||
    s === 'not_generated'
  ) {
    return 'pending';
  }
  if (
    s === 'failed' ||
    s === 'error' ||
    s === 'rejected' ||
    s === 'revoked' ||
    s === 'suspended' ||
    s === 'blocked' ||
    s === 'flagged' ||
    s === 'tampered' ||
    s === 'critical' ||
    s === 'high' ||
    s === 'validation_error'
  ) {
    return 'failed';
  }
  if (
    s === 'success' ||
    s === 'completed' ||
    s === 'active' ||
    s === 'verified' ||
    s === 'approved' ||
    s === 'authorized' ||
    s === 'quorum_reached' ||
    s === 'released' ||
    s === 'ready' ||
    s === 'encrypted' ||
    s === 'committed' ||
    s === 'unlocked' ||
    s === 'unlocked_locally' ||
    s === 'online' ||
    s === 'valid' ||
    s === 'clear' ||
    s === 'enabled'
  ) {
    return 'success';
  }

  if (fallbackTone === 'pass') return 'success';
  if (fallbackTone === 'fail') return 'failed';
  if (fallbackTone === 'warn') return 'pending';
  if (fallbackTone === 'info') return 'in_progress';
  if (fallbackTone === 'neutral') return 'expired';

  return 'pending';
}

export interface StatusBadgeProps {
  /** Primary typed variant */
  status?: StatusVariant;
  /** Optional explicit text; defaults to the variant's canonical label */
  label?: string;
  /** Legacy compatibility tone mapping when `status` is not specified */
  tone?: LegacyTone;
  /** Compact size support (`sm` or `md`) */
  size?: 'sm' | 'md';
  /** Toggle icon visibility (supports both showIcon and legacy withIcon) */
  showIcon?: boolean;
  withIcon?: boolean;
  /** Gently spin loader icon when status is in_progress */
  spin?: boolean;
  className?: string;
  'aria-label'?: string;
}

export function StatusBadge({
  status,
  label,
  tone,
  size = 'md',
  showIcon,
  withIcon = true,
  spin = false,
  className,
  'aria-label': ariaLabel,
}: StatusBadgeProps) {
  const resolvedVariant: StatusVariant = status ?? mapStatusVariant(label, tone);
  const config = STATUS_VARIANT_CONFIG[resolvedVariant];
  const displayLabel = label ?? config.label;
  const Icon = config.Icon;
  const iconVisible = showIcon ?? withIcon;

  return (
    <span
      role="status"
      aria-label={ariaLabel ?? `${displayLabel} (${config.label})`}
      className={cn(
        'inline-flex items-center justify-center rounded-full font-medium leading-none whitespace-nowrap select-none',
        size === 'sm' ? 'gap-1 px-2 py-0.5 text-[11px]' : 'gap-1.5 px-2.5 py-1 text-xs',
        config.className,
        className,
      )}
    >
      {iconVisible && (
        <Icon
          className={cn(
            'shrink-0',
            size === 'sm' ? 'h-3 w-3' : 'h-3.5 w-3.5',
            spin && resolvedVariant === 'in_progress' && 'motion-safe:animate-spin',
          )}
          aria-hidden={true}
        />
      )}
      <span>{displayLabel}</span>
    </span>
  );
}

export function DifficultyBadge({ difficulty }: { difficulty: 'easy' | 'medium' | 'hard' }) {
  const styles = {
    easy: 'bg-[#E9FAF2] text-[#51A978] dark:bg-[#51A978]/15 dark:text-[#6EE7A0]',
    medium: 'bg-[#E8F5FF] text-[#268BD2] dark:bg-[#268BD2]/15 dark:text-[#60B5F2]',
    hard: 'bg-[#FFF0F0] text-[#D16F6F] dark:bg-[#D16F6F]/15 dark:text-[#F28E8E]',
  };
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full px-2.5 py-0.5 font-mono text-[11px] font-medium capitalize leading-none',
        styles[difficulty],
      )}
    >
      {difficulty}
    </span>
  );
}
