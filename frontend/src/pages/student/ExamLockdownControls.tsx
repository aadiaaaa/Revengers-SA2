import { useState } from 'react';
import { KeyRound, ShieldAlert } from 'lucide-react';
import { studentApi } from '../../api/authClient';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';

/** Small lockdown status bar + invigilator/centre-admin authorized exit. */
export function ExamLockdownControls({ onAuthorized }: { onAuthorized: (by: string) => void }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ identifier: '', password: '', reason: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await studentApi.authorizeExit(form);
      setForm({ identifier: '', password: '', reason: '' });
      setOpen(false);
      onAuthorized(res.authorized_by);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authorization failed.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="fixed bottom-2 left-2 z-[60] flex items-center gap-2 rounded-md border border-amber-500/30 bg-background/95 px-2 py-1 text-[11px] text-amber-700 shadow-sm dark:text-amber-300">
        <ShieldAlert className="h-3.5 w-3.5" />
        <span>Secure exam mode — leaving this window is recorded</span>
        <button
          type="button"
          className="ml-1 inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-muted-foreground hover:bg-muted"
          onClick={() => setOpen(true)}
        >
          <KeyRound className="h-3 w-3" /> Invigilator
        </button>
      </div>
      <Dialog open={open} onOpenChange={(o) => !busy && setOpen(o)}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Authorized exam exit</DialogTitle>
            <DialogDescription>
              For invigilators or centre administrators of this centre only. Your answers stay saved; the exam
              timer keeps running.
            </DialogDescription>
          </DialogHeader>
          <form className="space-y-2" onSubmit={submit}>
            <input
              className="h-9 w-full rounded-md border border-border bg-background px-2 text-sm"
              placeholder="Invigilator username or email"
              autoComplete="off"
              value={form.identifier}
              onChange={(e) => setForm((f) => ({ ...f, identifier: e.target.value }))}
              required
            />
            <input
              type="password"
              className="h-9 w-full rounded-md border border-border bg-background px-2 text-sm"
              placeholder="Password"
              autoComplete="off"
              value={form.password}
              onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
              required
            />
            <input
              className="h-9 w-full rounded-md border border-border bg-background px-2 text-sm"
              placeholder="Reason (recorded in audit log)"
              minLength={4}
              value={form.reason}
              onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))}
              required
            />
            {error && <div className="text-xs text-red-600 dark:text-red-400">{error}</div>}
            <div className="flex justify-end gap-2 pt-1">
              <Button type="button" variant="ghost" size="sm" onClick={() => setOpen(false)} disabled={busy}>
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={busy}>
                {busy ? 'Verifying…' : 'Authorize exit'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
