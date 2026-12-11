import type {
  AdminStudentReportDetail,
  AdminStudentResultsResponse,
  AssignmentInclusionProof,
  AssignmentRegistry,
  BankExposureHealth,
  BankValidationReport,
  BulkGeneratePackagesResult,
  BulkImportResult,
  BulkVerifyPackagesResult,
  CentrePackageListResponse,
  CentreReleaseDashboardResponse,
  ContainmentRequestDetail,
  ContainmentRequestItem,
  CorrectResultsResponse,
  CryptoStatus,
  DashboardOverview,
  EncryptedPackageDetail,
  EvaluateResultsResponse,
  Exam,
  ExamOverlapAnalysis,
  ExportedCommitmentBundle,
  LeakMatchResult,
  ManifestInclusionProofResult,
  PaperManifestCommitItem,
  ForensicAnnotationItem,
  ForensicCaseDetail,
  ForensicCaseItem,
  ForensicEvidenceItem,
  ForensicFindingItem,
  ForensicReportItem,
  ForensicsOverview,
  GenerationJob,
  HardwareSecurityStatus,
  HealthStatus,
  SmsCapsuleIssueResponse,
  SmsCapsuleListResponse,
  SmsReleaseCapsuleItem,
  LockdownOverview,
  MerkleProofSibling,
  PackageVerificationResult,
  PaperDetail,
  PaperListResponse,
  PaperVersionItem,
  PaperVersionListResponse,
  PublicVerificationKey,
  PublishResultsResponse,
  PulseAnalysisRunItem,
  QuarantineRecordItem,
  Question,
  QuestionExposureEventItem,
  QuestionExposureState,
  QuestionListResponse,
  RadarSightingItem,
  WatermarkDecodeResult,
  RegenerationJobDetail,
  RegenerationJobItem,
  RegenerationOverview,
  RegistryIntegrityReport,
  RegistryLeafListResponse,
  ReleaseCertificate,
  ReleaseEvent,
  ReleaseRequest,
  ReleaseToken,
  ResultsOverviewResponse,
  SentinelDevice,
  SentinelEventListResponse,
  SentinelIncident,
  SentinelIncidentDetail,
  SentinelIncidentStatus,
  SentinelOverview,
  Setter,
  Topic,
  Trustee,
  TrusteeApproval,
  VerifyInclusionProofResult,
} from '../types/api';

import { getStoredAccessToken } from './authClient';
import type { OperationsMonitor } from '../types/operations';
import { API_ROOT } from '../lib/apiBase';

const API_BASE = API_ROOT;

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function adminHeader(adminToken?: string): Record<string, string> {
  const trimmed = adminToken?.trim();
  return trimmed ? { 'X-Admin-Token': trimmed } : {};
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const isFormData = init?.body instanceof FormData;
  const sessionTok = getStoredAccessToken();
  const baseHeaders: Record<string, string> = isFormData
    ? {}
    : { 'Content-Type': 'application/json' };
  if (sessionTok) {
    baseHeaders.Authorization = `Bearer ${sessionTok}`;
  }
  const headers: HeadersInit = {
    ...baseHeaders,
    ...((init?.headers as Record<string, string>) || {}),
  };

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // ignore non-json error body
    }
    throw new ApiError(detail, res.status);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  operationsMonitor: () => request<OperationsMonitor>('/admin/operations/monitor'),
  health: async (): Promise<HealthStatus> => {
    try {
      const res = await fetch(`${API_BASE}/health`);
      let body: Partial<HealthStatus> = {};
      try {
        body = (await res.json()) as Partial<HealthStatus>;
      } catch {
        // Non-JSON response (e.g. Vite proxy 500 when backend process is down or starting)
      }
      if (body.db_state) {
        return body as HealthStatus;
      }
      if (!res.ok) {
        return {
          status: 'offline',
          db_state: 'offline',
          database: 'postgresql',
          postgres_version: '',
          migrations_current: false,
          detail:
            res.status === 500
              ? 'Backend API unreachable or still starting (Vite proxy 500).'
              : `Health check failed with HTTP ${res.status}.`,
        };
      }
      return {
        status: body.status ?? 'ok',
        db_state: 'online',
        database: body.database ?? 'postgresql',
        postgres_version: body.postgres_version ?? '',
        migrations_current: body.migrations_current ?? true,
        detail: body.detail ?? null,
      };
    } catch {
      return {
        status: 'offline',
        db_state: 'offline',
        database: 'postgresql',
        postgres_version: '',
        migrations_current: false,
        detail: 'Unable to reach VAYRON API server.',
      };
    }
  },

  getOverview: (examId?: number) =>
    request<DashboardOverview>(`/dashboard/overview${examId ? `?exam_id=${examId}` : ''}`),

  // Topics
  listTopics: () => request<Topic[]>('/topics'),
  createTopic: (body: Partial<Topic>) => request<Topic>('/topics', { method: 'POST', body: JSON.stringify(body) }),
  updateTopic: (id: number, body: Partial<Topic>) =>
    request<Topic>(`/topics/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteTopic: (id: number) => request<void>(`/topics/${id}`, { method: 'DELETE' }),

  // Setters
  listSetters: () => request<Setter[]>('/setters'),
  createSetter: (body: Partial<Setter>) =>
    request<Setter>('/setters', { method: 'POST', body: JSON.stringify(body) }),
  updateSetter: (id: number, body: Partial<Setter>) =>
    request<Setter>(`/setters/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteSetter: (id: number) => request<void>(`/setters/${id}`, { method: 'DELETE' }),

  // Questions
  listQuestions: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v));
    });
    return request<QuestionListResponse>(`/questions?${qs.toString()}`);
  },
  createQuestion: (body: Partial<Question>) =>
    request<Question>('/questions', { method: 'POST', body: JSON.stringify(body) }),
  updateQuestion: (id: number, body: Partial<Question>) =>
    request<Question>(`/questions/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteQuestion: (id: number) => request<void>(`/questions/${id}`, { method: 'DELETE' }),
  importQuestionsFile: (file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<BulkImportResult>('/questions/import', { method: 'POST', body: form });
  },

  // Centres
  listCentres: (params?: { page?: number; page_size?: number; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.page) qs.set('page', String(params.page));
    if (params?.page_size) qs.set('page_size', String(params.page_size));
    if (params?.search) qs.set('search', params.search);
    const qStr = qs.toString();
    return request<{ items: Array<{ id: number; code: string; name: string; city: string; region: string; capacity: number; connectivity_mode: string; is_active: boolean }>; total: number }>(`/centres${qStr ? `?${qStr}` : ''}`);
  },
  createCentre: (body: { code: string; name: string; city: string; region: string; capacity?: number }) =>
    request('/centres', { method: 'POST', body: JSON.stringify(body) }),

  // Exams
  listExams: () => request<Exam[]>('/exams'),
  createExam: (body: Partial<Exam>) => request<Exam>('/exams', { method: 'POST', body: JSON.stringify(body) }),
  updateExam: (id: number, body: Partial<Exam>) =>
    request<Exam>(`/exams/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  validateExam: (id: number, paperCount?: number) =>
    request<BankValidationReport>(`/exams/${id}/validate${paperCount ? `?paper_count=${paperCount}` : ''}`),

  // Factory
  seedBenchmark: (reset = false) =>
    request<{ seeded: boolean; questions: number; topics?: number; setters?: number; centres?: number }>(
      `/factory/seed-benchmark?reset=${reset}`,
      { method: 'POST' }
    ),
  generatePapers: (body: {
    exam_id: number;
    seed: number;
    paper_count?: number;
    run_async?: boolean;
    auto_integrate?: boolean;
    bank_version?: string;
  }) =>
    request<GenerationJob>('/factory/generate', { method: 'POST', body: JSON.stringify(body) }),
  propagateJob: (jobId: number) =>
    request<GenerationJob>(`/factory/jobs/${jobId}/propagate`, { method: 'POST' }),
  listJobs: (examId?: number) =>
    request<GenerationJob[]>(`/factory/jobs${examId ? `?exam_id=${examId}` : ''}`),
  getJob: (jobId: number) => request<GenerationJob>(`/factory/jobs/${jobId}`),

  // Papers
  listPapers: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v));
    });
    return request<PaperListResponse>(`/papers?${qs.toString()}`);
  },
  getPaperDetail: (paperId: number) => request<PaperDetail>(`/papers/${paperId}`),

  // Feature 2: Cryptographic Packages & Integrity
  getCryptoStatus: (params?: { exam_id?: number; job_id?: number }) => {
    const qs = new URLSearchParams();
    if (params?.exam_id) qs.set('exam_id', String(params.exam_id));
    if (params?.job_id) qs.set('job_id', String(params.job_id));
    const qStr = qs.toString();
    return request<CryptoStatus>(`/crypto/status${qStr ? `?${qStr}` : ''}`);
  },
  getPublicVerificationKey: () => request<PublicVerificationKey>('/crypto/public-key'),
  listCentrePackages: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v));
    });
    return request<CentrePackageListResponse>(`/crypto/packages?${qs.toString()}`);
  },
  getPackageDetail: (packageId: number) =>
    request<EncryptedPackageDetail>(`/crypto/packages/${packageId}`),
  generatePackageForPaper: (paperId: number, forceNewVersion = false) =>
    request<EncryptedPackageDetail>(`/crypto/packages/generate/${paperId}`, {
      method: 'POST',
      body: JSON.stringify({ force_new_version: forceNewVersion }),
    }),
  generatePackagesBulk: (body: { exam_id?: number; job_id?: number; force_new_version?: boolean }) =>
    request<BulkGeneratePackagesResult>('/crypto/packages/generate-bulk', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  verifyPackage: (packageId: number) =>
    request<PackageVerificationResult>(`/crypto/packages/${packageId}/verify`, { method: 'POST' }),
  verifyPackagesBulk: (body: { exam_id?: number; job_id?: number }) =>
    request<BulkVerifyPackagesResult>('/crypto/packages/verify-bulk', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Feature 3: Merkle Tree Assignment Registry & Tamper-Evident Proofs
  getRegistryPublicKey: () => request<PublicVerificationKey>('/registry/public-key'),
  listRegistries: (examId?: number) =>
    request<AssignmentRegistry[]>(`/registry${examId ? `?exam_id=${examId}` : ''}`),
  commitRegistry: (
    body: {
      exam_id?: number;
      job_id?: number;
      create_new_version?: boolean;
      correction_reason?: string;
      initiated_by?: string;
    },
    adminToken?: string
  ) =>
    request<AssignmentRegistry>('/registry', {
      method: 'POST',
      headers: adminHeader(adminToken),
      body: JSON.stringify(body),
    }),
  listRegistryLeaves: (registryId: number, params: { search?: string; page?: number; page_size?: number }) => {
    const qs = new URLSearchParams();
    if (params.search) qs.set('search', params.search);
    if (params.page) qs.set('page', String(params.page));
    if (params.page_size) qs.set('page_size', String(params.page_size));
    return request<RegistryLeafListResponse>(`/registry/${registryId}/leaves?${qs.toString()}`);
  },
  getAssignmentProof: (registryId: number, centreId: number) =>
    request<AssignmentInclusionProof>(`/registry/${registryId}/proofs/${centreId}`),
  verifyInclusionProof: (body: {
    registry_id?: number;
    assignment_record: Record<string, unknown>;
    leaf_hash: string;
    siblings: MerkleProofSibling[];
    trusted_merkle_root?: string;
  }) =>
    request<VerifyInclusionProofResult>('/registry/proofs/verify', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  verifyRegistryIntegrity: (registryId: number) =>
    request<RegistryIntegrityReport>(`/registry/${registryId}/verify`, { method: 'POST' }),
  exportCommitmentBundle: (registryId: number) =>
    request<ExportedCommitmentBundle>(`/registry/${registryId}/commitment/export`),

  // Feature 4: Trustee Release Authorization & Offline Centre Unlocking
  listTrustees: () => request<Trustee[]>('/release/trustees'),
  bootstrapTrustees: (adminToken?: string) =>
    request<Trustee[]>('/release/trustees/bootstrap', {
      method: 'POST',
      headers: adminHeader(adminToken),
    }),
  revokeTrustee: (trusteeId: number, adminToken?: string) =>
    request<Trustee>(`/release/trustees/${trusteeId}/revoke`, {
      method: 'POST',
      headers: adminHeader(adminToken),
    }),
  listReleaseRequests: (examId?: number) =>
    request<ReleaseRequest[]>(`/release/requests${examId ? `?exam_id=${examId}` : ''}`),
  createReleaseRequest: (
    body: {
      exam_id?: number;
      registry_id?: number;
      release_scope: string;
      target_centre_id?: number | null;
      window_minutes: number;
      initiated_by: string;
    },
    adminToken?: string
  ) =>
    request<ReleaseRequest>('/release/requests', {
      method: 'POST',
      headers: adminHeader(adminToken),
      body: JSON.stringify(body),
    }),
  devSignTrusteeApproval: (requestId: number, trusteeId: number, adminToken?: string) =>
    request<TrusteeApproval>(`/release/requests/${requestId}/trustee-sign/${trusteeId}`, {
      method: 'POST',
      headers: adminHeader(adminToken),
    }),
  authorizeReleaseRequest: (requestId: number, adminToken?: string) =>
    request<{ certificate: ReleaseCertificate; tokens_issued: number; max_token_bytes: number }>(
      `/release/requests/${requestId}/authorize`,
      { method: 'POST', headers: adminHeader(adminToken) }
    ),
  revokeReleaseRequest: (requestId: number, reason: string, adminToken?: string) =>
    request<ReleaseRequest>(
      `/release/requests/${requestId}/revoke?reason=${encodeURIComponent(reason)}`,
      { method: 'POST', headers: adminHeader(adminToken) }
    ),
  prestageOfflineCentres: (body: { exam_id?: number; registry_id?: number }, adminToken?: string) =>
    request<{ registry_id: number; registry_version: number; offline_centres_prestaged: number }>(
      '/release/offline/prestage',
      { method: 'POST', headers: adminHeader(adminToken), body: JSON.stringify(body) }
    ),
  listReleaseTokens: (
    requestId: number,
    params?: { search?: string; connectivity_mode?: string; limit?: number }
  ) => {
    const qs = new URLSearchParams({ request_id: String(requestId) });
    if (params?.search) qs.set('search', params.search);
    if (params?.connectivity_mode) qs.set('connectivity_mode', params.connectivity_mode);
    qs.set('limit', String(params?.limit ?? 500));
    return request<ReleaseToken[]>(`/release/tokens?${qs.toString()}`);
  },
  getCentreReleaseDashboard: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v));
    });
    return request<CentreReleaseDashboardResponse>(`/release/centres?${qs.toString()}`);
  },
  unlockOfflineCentre: (centreCode: string, tokenB64: string) =>
    request<{ unlocked: boolean; receipt: Record<string, unknown> }>(
      `/release/offline/${encodeURIComponent(centreCode)}/unlock`,
      { method: 'POST', body: JSON.stringify({ token_b64: tokenB64 }) }
    ),
  unlockOnlineCentre: (centreId: number, tokenB64: string) =>
    request<{ unlocked: boolean; receipt: Record<string, unknown> }>(
      `/release/online/${centreId}/unlock`,
      { method: 'POST', body: JSON.stringify({ token_b64: tokenB64 }) }
    ),
  listReleaseEvents: (limit = 30) => request<ReleaseEvent[]>(`/release/events?limit=${limit}`),
  getPaperLifecycleSummary: (examId?: number) =>
    request<import('../types/api').PaperLifecycleSummary>(
      `/release/papers-lifecycle${examId ? `?exam_id=${examId}` : ''}`,
    ),

  // Examination Results & Performance Reports
  getResultsOverview: (examId?: number) =>
    request<ResultsOverviewResponse>(`/results/overview${examId ? `?exam_id=${examId}` : ''}`),
  listResultStudents: (params: {
    exam_id: number;
    search?: string;
    evaluation_status?: string;
    publication_status?: string;
    sort_by?: string;
    sort_dir?: string;
    page?: number;
    page_size?: number;
  }) => {
    const qs = new URLSearchParams({ exam_id: String(params.exam_id) });
    if (params.search) qs.set('search', params.search);
    if (params.evaluation_status && params.evaluation_status !== 'all') {
      qs.set('evaluation_status', params.evaluation_status);
    }
    if (params.publication_status && params.publication_status !== 'all') {
      qs.set('publication_status', params.publication_status);
    }
    if (params.sort_by) qs.set('sort_by', params.sort_by);
    if (params.sort_dir) qs.set('sort_dir', params.sort_dir);
    if (params.page) qs.set('page', String(params.page));
    if (params.page_size) qs.set('page_size', String(params.page_size));
    return request<AdminStudentResultsResponse>(`/results/students?${qs.toString()}`);
  },
  getStudentResultReport: (assignmentId: number) =>
    request<AdminStudentReportDetail>(`/results/students/${assignmentId}`),
  evaluateExamResults: (body: {
    exam_id: number;
    assignment_ids?: number[];
    re_evaluate?: boolean;
  }) =>
    request<EvaluateResultsResponse>('/results/evaluate', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  publishExamResults: (body: { exam_id: number; review_policy: 'full_review' | 'scores_only' }) =>
    request<PublishResultsResponse>('/results/publish', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  correctPublishedResults: (body: {
    exam_id: number;
    reason: string;
    review_policy?: 'full_review' | 'scores_only';
    assignment_id?: number;
  }) =>
    request<CorrectResultsResponse>('/results/correct', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // VAYRON SENTINEL Phase 1 — Super Admin Security Console
  getSentinelOverview: () => request<SentinelOverview>('/sentinel/overview'),
  listSentinelDevices: (centreId?: number) =>
    request<SentinelDevice[]>(`/sentinel/devices${centreId ? `?centre_id=${centreId}` : ''}`),
  enrollSentinelDevice: (body: {
    centre_id: number;
    device_code: string;
    hostname: string;
    public_key_pem: string;
    os_platform?: string;
    agent_version?: string;
    service_identity?: string;
  }) =>
    request<SentinelDevice>('/sentinel/devices', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  listSentinelEvents: (params: {
    centre_id?: number;
    device_id?: number;
    paper_id?: number;
    severity?: string;
    event_type?: string;
    date_from?: string;
    date_to?: string;
    search?: string;
    sort_by?: string;
    sort_dir?: string;
    page?: number;
    page_size?: number;
  }) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '' && v !== 'all') qs.set(k, String(v));
    });
    return request<SentinelEventListResponse>(`/sentinel/events?${qs.toString()}`);
  },
  listSentinelIncidents: (params?: { centre_id?: number; severity?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.centre_id) qs.set('centre_id', String(params.centre_id));
    if (params?.severity && params.severity !== 'all') qs.set('severity', params.severity);
    if (params?.status && params.status !== 'all') qs.set('status', params.status);
    const q = qs.toString();
    return request<SentinelIncident[]>(`/sentinel/incidents${q ? `?${q}` : ''}`);
  },
  getSentinelIncidentDetail: (incidentId: number) =>
    request<SentinelIncidentDetail>(`/sentinel/incidents/${incidentId}`),
  updateSentinelIncident: (
    incidentId: number,
    body: { status: SentinelIncidentStatus; investigation_notes?: string },
  ) =>
    request<SentinelIncidentDetail>(`/sentinel/incidents/${incidentId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  // VAYRON LOCKDOWN Phase 2 — Paper Versions, Containment & Quarantine
  getLockdownOverview: () => request<LockdownOverview>('/sentinel/lockdown/overview'),
  listPaperVersions: (params?: {
    centre_id?: number;
    status?: string;
    search?: string;
    page?: number;
    page_size?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params) {
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== '' && v !== 'all') qs.set(k, String(v));
      });
    }
    return request<PaperVersionListResponse>(`/sentinel/lockdown/versions?${qs.toString()}`);
  },
  supersedePaperVersion: (versionId: number, reason: string) =>
    request<PaperVersionItem>(`/sentinel/lockdown/versions/${versionId}/supersede`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  listContainmentRequests: (params?: { centre_id?: number; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.centre_id) qs.set('centre_id', String(params.centre_id));
    if (params?.status && params.status !== 'all') qs.set('status', params.status);
    const q = qs.toString();
    return request<ContainmentRequestItem[]>(`/sentinel/lockdown/requests${q ? `?${q}` : ''}`);
  },
  createContainmentRequest: (body: {
    centre_id: number;
    paper_id: number;
    paper_version?: number;
    incident_id?: number;
    device_id?: number;
    reason: string;
    quarantine_device?: boolean;
    quarantine_centre?: boolean;
    flag_paper_version?: boolean;
  }) =>
    request<ContainmentRequestDetail>('/sentinel/lockdown/requests', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getContainmentRequestDetail: (requestId: number) =>
    request<ContainmentRequestDetail>(`/sentinel/lockdown/requests/${requestId}`),
  approveContainmentRequest: (
    requestId: number,
    body: { approval_note: string; quarantine_device: boolean; quarantine_centre: boolean },
  ) =>
    request<ContainmentRequestDetail>(`/sentinel/lockdown/requests/${requestId}/approve`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  rejectContainmentRequest: (requestId: number, rejection_reason: string) =>
    request<ContainmentRequestDetail>(`/sentinel/lockdown/requests/${requestId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ rejection_reason }),
    }),
  listQuarantines: (params?: { centre_id?: number; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.centre_id) qs.set('centre_id', String(params.centre_id));
    if (params?.status && params.status !== 'all') qs.set('status', params.status);
    const q = qs.toString();
    return request<QuarantineRecordItem[]>(`/sentinel/lockdown/quarantine${q ? `?${q}` : ''}`);
  },
  releaseQuarantine: (quarantineId: number, release_reason: string) =>
    request<QuarantineRecordItem>(`/sentinel/lockdown/quarantine/${quarantineId}/release`, {
      method: 'POST',
      body: JSON.stringify({ release_reason }),
    }),

  // VAYRON REGENERATION Phase 3 — Replacement Generation, Distribution & Activation
  getRegenerationOverview: () =>
    request<RegenerationOverview>('/sentinel/regeneration/overview'),
  listRegenerationJobs: (params?: { centre_id?: number; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.centre_id) qs.set('centre_id', String(params.centre_id));
    if (params?.status && params.status !== 'all') qs.set('status', params.status);
    const q = qs.toString();
    return request<RegenerationJobItem[]>(`/sentinel/regeneration/jobs${q ? `?${q}` : ''}`);
  },
  createRegenerationJob: (body: {
    paper_id: number;
    original_version_number?: number;
    containment_request_id?: number;
    incident_id?: number;
  }) =>
    request<RegenerationJobDetail>('/sentinel/regeneration/jobs', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getRegenerationJobDetail: (jobId: number) =>
    request<RegenerationJobDetail>(`/sentinel/regeneration/jobs/${jobId}`),
  retryRegenerationJob: (jobId: number) =>
    request<RegenerationJobDetail>(`/sentinel/regeneration/jobs/${jobId}/retry`, {
      method: 'POST',
    }),
  deliverRegenerationJob: (jobId: number, allowOfflineBundleExportOnly = false) =>
    request<RegenerationJobDetail>(`/sentinel/regeneration/jobs/${jobId}/deliver`, {
      method: 'POST',
      body: JSON.stringify({ allow_offline_bundle_export_only: allowOfflineBundleExportOnly }),
    }),
  activateRegenerationJob: (jobId: number, activationNote?: string) =>
    request<RegenerationJobDetail>(`/sentinel/regeneration/jobs/${jobId}/activate`, {
      method: 'POST',
      body: JSON.stringify({ activation_note: activationNote || null }),
    }),

  // VAYRON FORENSICS Phase 4 — Digital Forensics Investigation Workspace
  getForensicsOverview: () => request<ForensicsOverview>('/forensics/overview'),
  listForensicCases: (params?: { status?: string; severity?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status && params.status !== 'all') qs.set('status', params.status);
    if (params?.severity && params.severity !== 'all') qs.set('severity', params.severity);
    if (params?.search?.trim()) qs.set('search', params.search.trim());
    const q = qs.toString();
    return request<ForensicCaseItem[]>(`/forensics/cases${q ? `?${q}` : ''}`);
  },
  createForensicCase: (body: {
    title: string;
    description: string;
    severity?: 'medium' | 'high' | 'critical';
    incident_id?: number;
    centre_id?: number;
    paper_id?: number;
    paper_version?: number;
    allow_multiple_for_incident?: boolean;
    assigned_investigator_user_id?: number;
  }) =>
    request<ForensicCaseDetail>('/forensics/cases', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getForensicCaseDetail: (caseId: number) =>
    request<ForensicCaseDetail>(`/forensics/cases/${caseId}`),
  assignForensicInvestigator: (caseId: number, investigator_user_id: number) =>
    request<ForensicCaseDetail>(`/forensics/cases/${caseId}/assign`, {
      method: 'POST',
      body: JSON.stringify({ investigator_user_id }),
    }),
  collectForensicEvidence: (caseId: number) =>
    request<{ collected_now: number; missing_sources: string[]; case_detail: ForensicCaseDetail }>(
      `/forensics/cases/${caseId}/collect`,
      { method: 'POST' },
    ),
  inspectForensicEvidence: (caseId: number, evidenceId: number) =>
    request<ForensicEvidenceItem>(`/forensics/cases/${caseId}/evidence/${evidenceId}/inspect`, {
      method: 'POST',
    }),
  verifyForensicEvidence: (caseId: number, evidenceId: number) =>
    request<{
      evidence: ForensicEvidenceItem;
      content_hash_valid: boolean;
      envelope_hash_valid: boolean;
      custody_chain_valid: boolean;
      source_record_present: boolean;
      sentinel_chain_valid: boolean | null;
      failure_reasons: string[];
    }>(`/forensics/cases/${caseId}/evidence/${evidenceId}/verify`, { method: 'POST' }),
  annotateForensicEvidence: (
    caseId: number,
    evidenceId: number,
    body: { content: string; parent_annotation_id?: number },
  ) =>
    request<ForensicAnnotationItem>(
      `/forensics/cases/${caseId}/evidence/${evidenceId}/annotations`,
      { method: 'POST', body: JSON.stringify(body) },
    ),
  exportForensicEvidence: (caseId: number, evidenceId: number, reason: string) =>
    request<{
      exported_at: string;
      case_code: string;
      evidence: ForensicEvidenceItem;
      sanitization_notice: string;
    }>(`/forensics/cases/${caseId}/evidence/${evidenceId}/export`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  createForensicFinding: (
    caseId: number,
    body: {
      category: string;
      title: string;
      description: string;
      supporting_evidence_ids: number[];
      contradicting_evidence_ids: number[];
      confidence_level: 'insufficient_evidence' | 'low' | 'moderate' | 'high';
      investigation_notes: string;
    },
  ) =>
    request<ForensicFindingItem>(`/forensics/cases/${caseId}/findings`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  reviewForensicFinding: (
    caseId: number,
    findingId: number,
    review_status: 'draft' | 'submitted_for_review' | 'verified' | 'rejected',
    review_note: string,
  ) =>
    request<ForensicFindingItem>(`/forensics/cases/${caseId}/findings/${findingId}/review`, {
      method: 'PATCH',
      body: JSON.stringify({ review_status, review_note }),
    }),
  generateForensicReport: (
    caseId: number,
    body: {
      executive_summary: string;
      recommendations: string[];
      amendment_reason?: string;
    },
  ) =>
    request<ForensicReportItem>(`/forensics/cases/${caseId}/reports`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  finalizeForensicReport: (caseId: number, reportId: number, approval_note?: string) =>
    request<ForensicReportItem>(`/forensics/cases/${caseId}/reports/${reportId}/finalize`, {
      method: 'POST',
      body: JSON.stringify({ approval_note: approval_note || null }),
    }),
  closeForensicCase: (caseId: number, closure_reason: string, final_findings_summary: string) =>
    request<ForensicCaseDetail>(`/forensics/cases/${caseId}/close`, {
      method: 'POST',
      body: JSON.stringify({ closure_reason, final_findings_summary }),
    }),
  downloadForensicReportPdf: async (caseId: number, reportId: number, filename: string) => {
    const tok = getStoredAccessToken();
    const res = await fetch(`${API_BASE}/forensics/cases/${caseId}/reports/${reportId}/pdf`, {
      headers: tok ? { Authorization: `Bearer ${tok}` } : {},
    });
    if (!res.ok) {
      throw new ApiError(`Failed to export PDF (${res.status})`, res.status);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  // Stage 1: SMS Offline Release Capsules (<=200B)
  provisionSmsCapsules: (
    examId: number,
    body: { centre_ids?: number[]; only_offline_centres?: boolean },
    adminToken?: string
  ) =>
    request<{
      exam_id: number;
      provisioned_count: number;
      hardware_security: HardwareSecurityStatus;
      results: Array<Record<string, unknown>>;
    }>(`/release/${examId}/capsules/provision`, {
      method: 'POST',
      headers: adminHeader(adminToken),
      body: JSON.stringify(body),
    }),
  issueSmsCapsules: (
    examId: number,
    body: {
      centre_ids?: number[];
      only_offline_centres?: boolean;
      valid_minutes?: number;
      provider_override?: string;
    },
    adminToken?: string
  ) =>
    request<SmsCapsuleIssueResponse>(`/release/${examId}/capsules`, {
      method: 'POST',
      headers: adminHeader(adminToken),
      body: JSON.stringify(body),
    }),
  listSmsCapsules: (examId: number, adminToken?: string, centreId?: number) =>
    request<SmsCapsuleListResponse>(
      `/release/${examId}/capsules${centreId ? `?centre_id=${centreId}` : ''}`,
      {
        headers: adminHeader(adminToken),
      }
    ),
  retrySmsCapsule: (capsuleId: number, adminToken?: string, providerOverride?: string) =>
    request<SmsReleaseCapsuleItem>(`/release/capsules/${capsuleId}/retry`, {
      method: 'POST',
      headers: adminHeader(adminToken),
      body: JSON.stringify({ provider_override: providerOverride ?? null }),
    }),
  revokeSmsCapsule: (capsuleId: number, reason: string, adminToken?: string) =>
    request<SmsReleaseCapsuleItem>(`/release/capsules/${capsuleId}/revoke`, {
      method: 'POST',
      headers: adminHeader(adminToken),
      body: JSON.stringify({ reason }),
    }),
  acknowledgeSmsCapsule: (capsuleId: number, deviceUid?: string, adminToken?: string) =>
    request<SmsReleaseCapsuleItem>(`/release/capsules/${capsuleId}/acknowledge`, {
      method: 'POST',
      headers: adminHeader(adminToken),
      body: JSON.stringify({ device_uid: deviceUid ?? null }),
    }),

  // Stage 2: Provable Paper Traceability
  listTraceableExams: () =>
    request<
      Array<{
        id: number;
        code: string;
        title: string;
        total_questions: number;
        max_allowed_overlap: number | null;
        active_job_id: number | null;
      }>
    >('/traceability/exams'),
  getExamOverlapStats: (examId: number, jobId?: number) =>
    request<ExamOverlapAnalysis>(
      `/traceability/exams/${examId}/overlap-stats${jobId ? `?job_id=${jobId}` : ''}`
    ),
  commitExamManifests: (examId: number, jobId?: number) =>
    request<PaperManifestCommitItem>(`/traceability/exams/${examId}/commit-manifests`, {
      method: 'POST',
      body: JSON.stringify({ job_id: jobId ?? null }),
    }),
  listExamManifests: (examId: number) =>
    request<PaperManifestCommitItem[]>(`/traceability/exams/${examId}/manifests`),
  verifyManifestProof: (commitId: number, centreId: number) =>
    request<ManifestInclusionProofResult>(`/traceability/manifests/${commitId}/proof/${centreId}`),
  matchLeakText: (examId: number, body: { texts?: string[]; question_ids?: number[]; commit_id?: number }) =>
    request<LeakMatchResult>(`/traceability/exams/${examId}/match-leak`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  matchLeakUpload: async (examId: number, file: File, commitId?: number): Promise<LeakMatchResult> => {
    const fd = new FormData();
    fd.append('file', file);
    const tok = getStoredAccessToken();
    const res = await fetch(
      `${API_BASE}/traceability/exams/${examId}/match-leak-upload${commitId ? `?commit_id=${commitId}` : ''}`,
      {
        method: 'POST',
        headers: tok ? { Authorization: `Bearer ${tok}` } : {},
        body: fd,
      }
    );
    if (!res.ok) {
      throw new ApiError(`Leak upload match failed (${res.status})`, res.status);
    }
    return (await res.json()) as LeakMatchResult;
  },

  // Stage 3: VAYRON PULSE Statistical Anomaly Engine
  runPulseAnalysis: (examId: number, createAdvisoryIncidents = true) =>
    request<PulseAnalysisRunItem>(`/pulse/exams/${examId}/analyze`, {
      method: 'POST',
      body: JSON.stringify({ create_advisory_incidents: createAdvisoryIncidents }),
    }),
  listPulseRuns: (examId: number) =>
    request<PulseAnalysisRunItem[]>(`/pulse/exams/${examId}/runs`),
  reviewPulseFinding: (
    findingId: number,
    decision: 'confirmed_review' | 'dismissed',
    note: string
  ) =>
    request<{ id: number; finding_code: string; review_status: string }>(`/pulse/findings/${findingId}/review`, {
      method: 'POST',
      body: JSON.stringify({ decision, note }),
    }),

  // Stage 4: Question Exposure Ledger
  getExposureHealth: (examId?: number) =>
    request<BankExposureHealth>(`/exposure/health${examId ? `?exam_id=${examId}` : ''}`),
  listExposureEvents: (questionId?: number, limit = 50) =>
    request<QuestionExposureEventItem[]>(
      `/exposure/events?limit=${limit}${questionId ? `&question_id=${questionId}` : ''}`
    ),
  transitionQuestionExposure: (
    questionId: number,
    body: { new_state: QuestionExposureState; reason: string; exam_id?: number; source_ref?: string }
  ) =>
    request<{ event: Record<string, unknown>; bank_health: BankExposureHealth }>(
      `/exposure/questions/${questionId}/transition`,
      {
        method: 'POST',
        body: JSON.stringify(body),
      }
    ),

  // Stage 5: VAYRON RADAR Leak Surveillance
  getRadarCapability: () =>
    request<{ ocr_available: boolean; engine: string; note?: string }>('/radar/capability'),
  listRadarSightings: (examId: number) =>
    request<RadarSightingItem[]>(`/radar/exams/${examId}/sightings`),
  scanMockRadarFeed: (examId: number, injectRealQuestionSample = false) =>
    request<RadarSightingItem[]>(`/radar/exams/${examId}/scan-mock`, {
      method: 'POST',
      body: JSON.stringify({ inject_real_question_sample: injectRealQuestionSample }),
    }),
  submitRadarText: (
    examId: number,
    body: { text: string; source_channel?: string; source_url?: string }
  ) =>
    request<RadarSightingItem>(`/radar/exams/${examId}/submit-text`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  submitRadarUpload: async (examId: number, file: File): Promise<RadarSightingItem> => {
    const fd = new FormData();
    fd.append('file', file);
    const tok = getStoredAccessToken();
    const res = await fetch(`${API_BASE}/radar/exams/${examId}/submit-upload`, {
      method: 'POST',
      headers: tok ? { Authorization: `Bearer ${tok}` } : {},
      body: fd,
    });
    if (!res.ok) throw new ApiError(`RADAR upload failed (${res.status})`, res.status);
    return (await res.json()) as RadarSightingItem;
  },
  reviewRadarSighting: (
    sightingId: number,
    decision: 'confirmed_leak' | 'false_positive',
    note: string
  ) =>
    request<RadarSightingItem>(`/radar/sightings/${sightingId}/review`, {
      method: 'POST',
      body: JSON.stringify({ decision, note }),
    }),

  // Stage 6: Screen Watermark Decoder
  decodeWatermarkUpload: async (file: File, attachCaseId?: number): Promise<WatermarkDecodeResult> => {
    const fd = new FormData();
    fd.append('file', file);
    const tok = getStoredAccessToken();
    const res = await fetch(
      `${API_BASE}/watermark/decode-upload${attachCaseId ? `?attach_case_id=${attachCaseId}` : ''}`,
      {
        method: 'POST',
        headers: tok ? { Authorization: `Bearer ${tok}` } : {},
        body: fd,
      }
    );
    if (!res.ok) throw new ApiError(`Watermark decode failed (${res.status})`, res.status);
    return (await res.json()) as WatermarkDecodeResult;
  },
  decodeWatermarkPayload: (payloadHex: string, attachCaseId?: number) =>
    request<WatermarkDecodeResult>('/watermark/decode-payload', {
      method: 'POST',
      body: JSON.stringify({ payload_hex: payloadHex, attach_case_id: attachCaseId ?? null }),
    }),

  // Stage 8: Forensic Offline Bundle & Whistleblower Intake
  downloadForensicOfflineBundle: async (caseId: number, caseCode: string) => {
    const tok = getStoredAccessToken();
    const res = await fetch(`${API_BASE}/forensics/cases/${caseId}/offline-bundle`, {
      headers: tok ? { Authorization: `Bearer ${tok}` } : {},
    });
    if (!res.ok) throw new ApiError(`Offline bundle export failed (${res.status})`, res.status);
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${caseCode}-forensic-bundle.zip`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  },
  submitWhistleblowerTip: (body: {
    category: string;
    summary_text: string;
    exam_id?: number;
    centre_code_hint?: string;
    attachment_excerpt?: string;
  }) =>
    request<{
      report_code: string;
      tracking_code: string;
      status: string;
      attachment_sha256: string | null;
      receipt_signature_b64: string;
      submitted_at: string;
    }>('/whistleblower/submit', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  lookupWhistleblowerTip: (trackingCode: string) =>
    request<{
      report_code: string;
      category: string;
      status: string;
      linked_case_id: number | null;
      reviewer_note: string | null;
      submitted_at: string;
      updated_at: string;
    }>(`/whistleblower/status/${encodeURIComponent(trackingCode)}`),
  listWhistleblowerReports: () =>
    request<Array<{
      id: number;
      report_code: string;
      exam_id: number | null;
      centre_code_hint: string | null;
      category: string;
      summary_text: string;
      attachment_sha256: string | null;
      matched_question_ids: number[];
      status: string;
      linked_case_id: number | null;
      reviewed_by: string | null;
      reviewer_note: string | null;
      created_at: string;
    }>>('/forensics/whistleblower'),
  triageWhistleblowerReport: (
    reportId: number,
    body: {
      new_status: 'submitted' | 'under_review' | 'linked_to_case' | 'dismissed';
      note?: string;
      create_case?: boolean;
      link_case_id?: number;
    }
  ) =>
    request<{ id: number; report_code: string; status: string; linked_case_id: number | null }>(
      `/forensics/whistleblower/${reportId}/triage`,
      { method: 'POST', body: JSON.stringify(body) }
    ),
};
