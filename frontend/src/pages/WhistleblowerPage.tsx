import { useState } from 'react';
import { ArrowLeft, CheckCircle2, FileWarning, Search, Shield } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import { Button } from '@/components/ui/button';
import { ThemeToggle } from '@/components/ui/theme-toggle';

export function WhistleblowerPage() {
  const [tab, setTab] = useState<'submit' | 'status'>('submit');
  const [category, setCategory] = useState('paper_leak');
  const [centreHint, setCentreHint] = useState('');
  const [summaryText, setSummaryText] = useState('');
  const [excerpt, setExcerpt] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [receipt, setReceipt] = useState<{
    report_code: string;
    tracking_code: string;
    status: string;
    attachment_sha256: string | null;
    receipt_signature_b64: string;
    submitted_at: string;
  } | null>(null);

  const [lookupCode, setLookupCode] = useState('');
  const [lookupResult, setLookupResult] = useState<{
    report_code: string;
    category: string;
    status: string;
    linked_case_id: number | null;
    reviewer_note: string | null;
    submitted_at: string;
    updated_at: string;
  } | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setReceipt(null);
    try {
      const res = await api.submitWhistleblowerTip({
        category,
        summary_text: summaryText,
        centre_code_hint: centreHint || undefined,
        attachment_excerpt: excerpt || undefined,
      });
      setReceipt(res);
      setSummaryText('');
      setExcerpt('');
      setCentreHint('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit report.');
    } finally {
      setBusy(false);
    }
  }

  async function handleLookup(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setLookupResult(null);
    try {
      const res = await api.lookupWhistleblowerTip(lookupCode.trim());
      setLookupResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Report tracking code not found.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-background text-foreground px-4 py-8 sm:px-8">
      <div className="mx-auto max-w-2xl space-y-6">
        <div className="flex items-center justify-between">
          <Link
            to="/login"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Sign In
          </Link>
          <ThemeToggle />
        </div>

        <header className="space-y-2 border-b border-border pb-5">
          <div className="inline-flex items-center gap-2 rounded-full border border-border bg-muted/40 px-3 py-1 text-[11px] font-medium text-muted-foreground">
            <Shield className="h-3.5 w-3.5" />
            Zero-Account Anonymous Integrity Channel
          </div>
          <h1 className="text-xl font-semibold tracking-tight text-foreground">
            Anonymous Examination Integrity &amp; Leak Intake
          </h1>
          <p className="text-xs leading-relaxed text-muted-foreground">
            Submit leak evidence, coercion warnings, or malpractice reports without authentication. Submitter IP
            addresses and browser headers are never recorded in PostgreSQL; only your one-way SHA-256 tracking
            digest and signed cryptographic receipt are returned.
          </p>
        </header>

        <div className="flex gap-2">
          <Button
            type="button"
            variant={tab === 'submit' ? 'default' : 'outline'}
            size="sm"
            onClick={() => {
              setTab('submit');
              setError(null);
            }}
          >
            <FileWarning className="h-3.5 w-3.5" />
            Submit Anonymous Tip
          </Button>
          <Button
            type="button"
            variant={tab === 'status' ? 'default' : 'outline'}
            size="sm"
            onClick={() => {
              setTab('status');
              setError(null);
            }}
          >
            <Search className="h-3.5 w-3.5" />
            Track Status
          </Button>
        </div>

        {error && (
          <div className="rounded-lg border border-destructive/25 bg-destructive/10 px-4 py-2.5 text-xs text-destructive">
            {error}
          </div>
        )}

        {tab === 'submit' ? (
          <div className="space-y-4">
            <form onSubmit={(e) => void handleSubmit(e)} className="gp-card p-5 space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Incident Category</label>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="gp-input w-full px-3 py-2 text-xs"
                  >
                    <option value="paper_leak">Suspected Question / Paper Leak</option>
                    <option value="coercion">Staff / Centre Coercion</option>
                    <option value="bribery">Bribery or Malpractice Offer</option>
                    <option value="technical_tampering">Device / Agent Tampering</option>
                    <option value="impersonation">Candidate Impersonation</option>
                    <option value="other">Other Integrity Concern</option>
                  </select>
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Centre Code Hint (optional)</label>
                  <input
                    value={centreHint}
                    onChange={(e) => setCentreHint(e.target.value)}
                    placeholder="e.g. CTR-001"
                    className="gp-input w-full px-3 py-2 text-xs"
                  />
                </div>
              </div>

              <div className="space-y-1">
                <label className="text-xs font-medium text-foreground">Incident Description</label>
                <textarea
                  required
                  minLength={12}
                  rows={4}
                  value={summaryText}
                  onChange={(e) => setSummaryText(e.target.value)}
                  placeholder="Describe what happened, channel or URL observed, and approximate time..."
                  className="gp-input w-full px-3 py-2 text-xs"
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-medium text-foreground">Leaked Text Excerpt (optional)</label>
                <textarea
                  rows={3}
                  value={excerpt}
                  onChange={(e) => setExcerpt(e.target.value)}
                  placeholder="Paste any circulated question excerpt for automatic question-bank matching..."
                  className="gp-input w-full px-3 py-2 text-xs font-mono"
                />
              </div>

              <Button type="submit" disabled={busy || summaryText.trim().length < 12}>
                {busy ? 'Submitting Securely…' : 'Submit Anonymous Report'}
              </Button>
            </form>

            {receipt && (
              <div className="gp-card border-emerald-500/30 bg-emerald-500/5 p-5 space-y-2 text-xs">
                <div className="flex items-center gap-2 font-semibold text-emerald-700 dark:text-emerald-300">
                  <CheckCircle2 className="h-4 w-4" />
                  <span>Signed Receipt Issued — Save Your Tracking Code Now</span>
                </div>
                <p className="text-muted-foreground">
                  This tracking code is NOT recoverable once closed; only its SHA-256 hash is stored server-side.
                </p>
                <div className="grid grid-cols-1 gap-1.5 rounded-md border border-border bg-background p-3 font-mono text-[11px]">
                  <div>
                    <span className="text-muted-foreground">Report Code: </span>
                    <span className="font-semibold text-foreground">{receipt.report_code}</span>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Tracking Code: </span>
                    <span className="font-semibold text-foreground">{receipt.tracking_code}</span>
                  </div>
                  <div className="truncate">
                    <span className="text-muted-foreground">Ed25519 Receipt Sig: </span>
                    <span>{receipt.receipt_signature_b64}</span>
                  </div>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            <form onSubmit={(e) => void handleLookup(e)} className="gp-card p-5 space-y-3">
              <label className="text-xs font-medium text-foreground">Enter One-Time Tracking Code</label>
              <div className="flex gap-2">
                <input
                  required
                  value={lookupCode}
                  onChange={(e) => setLookupCode(e.target.value)}
                  placeholder="WBTRK-..."
                  className="gp-input flex-1 px-3 py-2 text-xs font-mono"
                />
                <Button type="submit" disabled={busy}>
                  Check Status
                </Button>
              </div>
            </form>

            {lookupResult && (
              <div className="gp-card p-5 space-y-2 text-xs">
                <div className="font-mono font-semibold text-foreground">{lookupResult.report_code}</div>
                <div className="text-muted-foreground">
                  Status: <span className="font-semibold text-foreground uppercase">{lookupResult.status}</span> · Category:{' '}
                  {lookupResult.category}
                </div>
                {lookupResult.linked_case_id && (
                  <div className="text-emerald-700 dark:text-emerald-300">
                    Triaged into Forensic Investigation Case #{lookupResult.linked_case_id}
                  </div>
                )}
                {lookupResult.reviewer_note && (
                  <div className="rounded border border-border bg-muted/30 p-2.5 text-muted-foreground">
                    Investigator Note: {lookupResult.reviewer_note}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
