import { AlertCircle, CheckCircle2, Clock, XCircle } from 'lucide-react';

type Tone = 'pass' | 'warn' | 'fail' | 'neutral' | 'info';

const TONE_STYLES: Record<Tone, string> = {
  pass: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  warn: 'border-amber-200 bg-amber-50 text-amber-800',
  fail: 'border-red-200 bg-red-50 text-red-800',
  info: 'border-blue-200 bg-blue-50 text-blue-800',
  neutral: 'border-slate-200 bg-slate-100 text-slate-700',
};

export function StatusBadge({
  label,
  tone = 'neutral',
  withIcon = true,
}: {
  label: string;
  tone?: Tone;
  withIcon?: boolean;
}) {
  const Icon =
    tone === 'pass'
      ? CheckCircle2
      : tone === 'warn'
        ? AlertCircle
        : tone === 'fail'
          ? XCircle
          : Clock;

  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-xs font-medium ${TONE_STYLES[tone]}`}
    >
      {withIcon && <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />}
      <span>{label}</span>
    </span>
  );
}

export function DifficultyBadge({ difficulty }: { difficulty: 'easy' | 'medium' | 'hard' }) {
  const styles = {
    easy: 'border-emerald-200 bg-emerald-50 text-emerald-800',
    medium: 'border-sky-200 bg-sky-50 text-sky-800',
    hard: 'border-rose-200 bg-rose-50 text-rose-800',
  };
  return (
    <span
      className={`inline-flex items-center rounded border px-2 py-0.5 font-mono text-[11px] font-medium capitalize ${styles[difficulty]}`}
    >
      {difficulty}
    </span>
  );
}
