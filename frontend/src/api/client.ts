import type {
  AssignmentInclusionProof,
  AssignmentRegistry,
  BankValidationReport,
  BulkGeneratePackagesResult,
  BulkImportResult,
  BulkVerifyPackagesResult,
  CentrePackageListResponse,
  CentreReleaseDashboardResponse,
  CryptoStatus,
  DashboardOverview,
  EncryptedPackageDetail,
  Exam,
  ExportedCommitmentBundle,
  GenerationJob,
  HealthStatus,
  MerkleProofSibling,
  PackageVerificationResult,
  PaperDetail,
  PaperListResponse,
  PublicVerificationKey,
  Question,
  QuestionListResponse,
  RegistryIntegrityReport,
  RegistryLeafListResponse,
  ReleaseCertificate,
  ReleaseEvent,
  ReleaseRequest,
  ReleaseToken,
  Setter,
  Topic,
  Trustee,
  TrusteeApproval,
  VerifyInclusionProofResult,
} from '../types/api';

import { getStoredAccessToken } from './authClient';

const API_BASE = '/api';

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
        detail: 'Unable to reach Ghost Paper 2.0 API server.',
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
};
