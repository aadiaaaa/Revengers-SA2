import { useCallback, useEffect, useState } from 'react';
import { Radio, RefreshCw, ScanSearch, ShieldAlert, Upload } from 'lucide-react';
import { api } from '../api/client';
import { CorbelMetricCard, CorbelPageHeader } from '@/components/ui/corbel-kit';
import { StatusBadge } from '@/components/ui/status-badge';
import { Button } from '@/components/ui/button';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type { RadarSightingItem, WatermarkDecodeResult } from '../types/api';

interface ExamOpt {
  id: number;
  code: string;
  title: string;
}

export function RadarWatermarkPage() {
  const [exams, setExams] = useState<ExamOpt[]>([]);
  const [selectedExamId, setSelectedExamId] = useState<number | undefined>(undefined);
  const [sightings, setSightings] = useState<RadarSightingItem[]>([]);
  const [ocrCap, setOcrCap] = useState<{ ocr_available: boolean; engine: string; note?: string } | null>(null);

  const [submitText, setSubmitText] = useState('');
  const [submitChannel, setSubmitChannel] = useState('telegram_tip_submission');
  const [radarFile, setRadarFile] = useState<File | null>(null);

  const [wmFile, setWmFile] = useState<File | null>(null);
  const [wmCaseId, setWmCaseId] = useState('');
  const [wmResult, setWmResult] = useState<WatermarkDecodeResult | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const loadData = useCallback(async (examId?: number) => {
    setBusy(true);
    setError(null);
    try {
      const [exList, cap] = await Promise.all([
        api.listTraceableExams(),
        api.getRadarCapability().catch(() => null),
      ]);
      setExams(exList);
      setOcrCap(cap);
      const tid = examId ?? selectedExamId ?? exList[0]?.id;
      if (tid && tid !== selectedExamId) setSelectedExamId(tid);
      if (tid) {
        setSightings(await api.listRadarSightings(tid));
      } else {
        setSightings([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load RADAR surveillance feed.');
    } finally {
      setBusy(false);
    }
  }, [selectedExamId]);

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleScanMock = async (injectSample: boolean) => {
    if (!selectedExamId) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const res = await api.scanMockRadarFeed(selectedExamId, injectSample);
      setBanner(`Scanned mock RADAR feed (${res.length} artifact(s) processed, SHA-256 deduplication active).`);
      await loadData(selectedExamId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Mock feed scan failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleIngestArtifact = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedExamId) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      let item: RadarSightingItem;
      if (radarFile) {
        item = await api.submitRadarUpload(selectedExamId, radarFile);
        setRadarFile(null);
      } else {
        item = await api.submitRadarText(selectedExamId, {
          text: submitText,
          source_channel: submitChannel,
        });
        setSubmitText('');
      }
      setBanner(
        item.deduplicated
          ? `Deduplicated duplicate sighting ${item.sighting_code} (sighting_count=${item.sighting_count}).`
          : `Ingested RADAR sighting ${item.sighting_code} (${item.matched_question_ids.length} matched question(s)).`
      );
      await loadData(selectedExamId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'RADAR ingestion failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleDecodeWatermark = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!wmFile) return;
    setBusy(true);
    setError(null);
    try {
      const cid = wmCaseId.trim() ? Number(wmCaseId.trim()) : undefined;
      const res = await api.decodeWatermarkUpload(wmFile, cid);
      setWmResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Watermark decoding failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Stages 5 & 6 · VAYRON RADAR & Screen Watermark"
        title="Leak Surveillance & Forensic Screenshot Attribution"
        description="Modular external sighting ingestion with SHA-256 deduplication, Exposure Ledger escalation, and HMAC-verified spatial ECC screen watermark decoding."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedExamId ?? ''}
              onChange={(e) => {
                const nid = Number(e.target.value);
                setSelectedExamId(nid);
                void loadData(nid);
              }}
              className="rounded-lg border border-border bg-card px-3 py-1.5 text-xs text-foreground"
            >
              {exams.map((ex) => (
                <option key={ex.id} value={ex.id}>
                  {ex.code} — {ex.title}
                </option>
              ))}
            </select>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void loadData(selectedExamId)}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button size="sm" variant="outline" disabled={busy || !selectedExamId} onClick={() => void handleScanMock(true)}>
              <Radio className="h-3.5 w-3.5" />
              Run Mock Feed Demo
            </Button>
          </div>
        }
      />

      {error && (
        <div className="rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          {error}
        </div>
      )}
      {banner && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-700 dark:text-emerald-300">
          {banner}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <CorbelMetricCard
          label="RADAR Sightings"
          value={sightings.length}
          footer={`Confirmed leaks: ${sightings.filter((s) => s.review_status === 'confirmed_leak').length}`}
        />
        <CorbelMetricCard
          label="OCR Engine Capability"
          value={ocrCap?.ocr_available ? 'Tesseract Ready' : 'Text Fallback Only'}
          footer={ocrCap?.engine ?? 'Probing...'}
        />
        <CorbelMetricCard
          label="Screen Watermark ECC"
          value="3x Spatial Tile + HMAC"
          footer="128-bit session payload survives crop/scale"
        />
      </div>

      {/* Stage 5 Submission & Sightings Queue */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <form onSubmit={handleIngestArtifact} className="gp-card p-5 space-y-3 lg:col-span-5">
          <h2 className="text-sm font-semibold text-foreground">Submit External Leak Artifact</h2>
          <input
            type="text"
            value={submitChannel}
            onChange={(e) => setSubmitChannel(e.target.value)}
            placeholder="Source channel (e.g. telegram, pastebin, whistleblower)"
            className="w-full rounded-lg border border-border bg-background px-3 py-1.5 text-xs text-foreground"
          />
          <textarea
            rows={4}
            value={submitText}
            onChange={(e) => setSubmitText(e.target.value)}
            placeholder="Paste suspected leaked excerpt or URL text..."
            className="w-full rounded-lg border border-border bg-background p-2.5 font-mono text-xs text-foreground"
          />
          <input
            type="file"
            accept=".txt,.csv,.png,.jpg,.jpeg"
            onChange={(e) => setRadarFile(e.target.files?.[0] ?? null)}
            className="text-xs text-muted-foreground"
          />
          <Button type="submit" size="sm" disabled={busy || !selectedExamId}>
            <Upload className="h-3.5 w-3.5" />
            Ingest &amp; Correlate Sighting
          </Button>
        </form>

        <form onSubmit={handleDecodeWatermark} className="gp-card p-5 space-y-3 lg:col-span-7">
          <div className="flex items-center gap-2">
            <ScanSearch className="h-4 w-4 text-primary" />
            <h2 className="text-sm font-semibold text-foreground">Decode Per-Student Screen Watermark (PNG Screenshot)</h2>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <input
              type="file"
              accept=".png"
              onChange={(e) => setWmFile(e.target.files?.[0] ?? null)}
              className="text-xs text-muted-foreground"
            />
            <input
              type="text"
              value={wmCaseId}
              onChange={(e) => setWmCaseId(e.target.value)}
              placeholder="Optional ForensicCase ID"
              className="w-44 rounded-lg border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground"
            />
            <Button type="submit" size="sm" disabled={busy || !wmFile}>
              Decode &amp; Verify HMAC
            </Button>
          </div>
          {wmResult && (
            <div className="rounded-lg border border-border bg-muted/50 p-3 text-xs space-y-1 font-mono">
              {wmResult.decoded ? (
                <>
                  <div className="text-emerald-700 dark:text-emerald-300 font-semibold">
                    DECODED VALID SESSION WATERMARK (Confidence {wmResult.confidence})
                  </div>
                  <div>
                    Centre: {wmResult.centre_code ?? wmResult.centre_id} · Student: {wmResult.candidate_code ?? wmResult.student_id} ·
                    Seat: {wmResult.seat_number ?? 'N/A'} · Paper v{wmResult.paper_version}
                  </div>
                  <div className="truncate text-muted-foreground">
                    Token: {wmResult.token_code ?? wmResult.payload_hex} · Image SHA-256: {wmResult.image_sha256?.slice(0, 20)}...
                  </div>
                  {wmResult.forensic_evidence_code && (
                    <div className="text-primary">Attached to Forensic Evidence: {wmResult.forensic_evidence_code}</div>
                  )}
                </>
              ) : (
                <div className="text-destructive">Decode failed: {wmResult.reason}</div>
              )}
            </div>
          )}
        </form>
      </div>

      <section className="gp-card overflow-hidden">
        <div className="border-b border-border px-5 py-3 text-sm font-semibold text-foreground">
          VAYRON RADAR Sightings Queue ({sightings.length})
        </div>
        <Table className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Sighting</TableHead>
              <TableHead>Channel / Source</TableHead>
              <TableHead>Matches / Confidence</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Review</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {sightings.map((s) => (
              <TableRow key={s.id}>
                <TableCell className="font-mono font-semibold text-foreground">
                  {s.sighting_code}
                  <div className="text-[10px] text-muted-foreground">Seen x{s.sighting_count}</div>
                </TableCell>
                <TableCell className="font-mono text-muted-foreground">
                  {s.source_channel} {s.is_mock_source ? '[MOCK DEMO]' : ''}
                </TableCell>
                <TableCell className="font-mono tabular-nums">
                  {s.matched_question_ids.length} Qs · conf {s.confidence_score} · {s.attribution_status}
                </TableCell>
                <TableCell>
                  <StatusBadge
                    size="sm"
                    status={
                      s.review_status === 'confirmed_leak'
                        ? 'failed'
                        : s.review_status === 'false_positive'
                          ? 'expired'
                          : 'in_review'
                    }
                    label={s.review_status.toUpperCase()}
                  />
                </TableCell>
                <TableCell className="text-right space-x-1.5">
                  {s.review_status === 'queued' && (
                    <>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busy}
                        onClick={async () => {
                          await api.reviewRadarSighting(s.id, 'confirmed_leak', 'Confirmed external leak');
                          await loadData(selectedExamId);
                        }}
                      >
                        <ShieldAlert className="h-3 w-3" />
                        Confirm Leak
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busy}
                        onClick={async () => {
                          await api.reviewRadarSighting(s.id, 'false_positive', 'Unrelated public chatter');
                          await loadData(selectedExamId);
                        }}
                      >
                        False Positive
                      </Button>
                    </>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </section>
    </div>
  );
}
