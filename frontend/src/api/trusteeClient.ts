import { API_ROOT } from '../lib/apiBase';
import { getStoredAccessToken } from './authClient';
import { ApiError } from './client';
import type { MerkleProofSibling } from '../types/api';
import type {
  TrusteeAuditRecord,
  TrusteeAuthLoginResponse,
  TrusteeCentreReadinessResponse,
  TrusteeInclusionProof,
  TrusteeIntegrityReport,
  TrusteeMonitoring,
  TrusteeOverview,
  TrusteePortalProfile,
  TrusteePortalRequest,
  TrusteeProofVerifyResult,
  TrusteeSecurityAlert,
} from '../types/trustee';

const API_BASE = `${API_ROOT}/trustee`;

async function trusteeRequest<T>(
  path: string,
  token: string | null,
  init?: RequestInit
): Promise<T> {
  const effectiveToken = token || getStoredAccessToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((init?.headers as Record<string, string>) || {}),
  };
  if (effectiveToken) {
    if (effectiveToken.startsWith('gpsess_')) {
      headers.Authorization = `Bearer ${effectiveToken}`;
    } else {
      headers['X-Trustee-Token'] = effectiveToken;
    }
  }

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
      // ignore non-json body
    }
    throw new ApiError(detail, res.status);
  }
  return res.json() as Promise<T>;
}

export const trusteeApi = {
  login: (trusteeCode: string, token: string) =>
    trusteeRequest<TrusteeAuthLoginResponse>('/auth/login', null, {
      method: 'POST',
      body: JSON.stringify({ trustee_code: trusteeCode, token }),
    }),

  getOverview: (token: string) => trusteeRequest<TrusteeOverview>('/overview', token),

  listRequests: (
    token: string,
    params?: { status?: string; search?: string }
  ) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set('status', params.status);
    if (params?.search) qs.set('search', params.search);
    const q = qs.toString();
    return trusteeRequest<TrusteePortalRequest[]>(`/requests${q ? `?${q}` : ''}`, token);
  },

  getRequestDetail: (token: string, requestId: number) =>
    trusteeRequest<TrusteePortalRequest>(`/requests/${requestId}`, token),

  verifyIntegrity: (token: string, requestId: number, centreId?: number) => {
    const qs = centreId ? `?centre_id=${centreId}` : '';
    return trusteeRequest<TrusteeIntegrityReport>(
      `/requests/${requestId}/verify-integrity${qs}`,
      token,
      { method: 'POST' }
    );
  },

  getInclusionProof: (token: string, requestId: number, centreId: number) =>
    trusteeRequest<TrusteeInclusionProof>(`/requests/${requestId}/proofs/${centreId}`, token),

  verifyInclusionProof: (
    token: string,
    body: {
      registry_id: number;
      assignment_record: Record<string, unknown>;
      leaf_hash: string;
      siblings: MerkleProofSibling[];
    }
  ) =>
    trusteeRequest<TrusteeProofVerifyResult>('/proofs/verify', token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  approveRequest: (
    token: string,
    requestId: number,
    body: { trustee_id: number; confirm_verification: boolean }
  ) =>
    trusteeRequest<TrusteePortalRequest>(`/requests/${requestId}/approve`, token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  rejectRequest: (
    token: string,
    requestId: number,
    body: { trustee_id: number; reason: string }
  ) =>
    trusteeRequest<TrusteePortalRequest>(`/requests/${requestId}/reject`, token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  listCentres: (
    token: string,
    params: {
      registry_id?: number;
      connectivity_mode?: string;
      readiness?: string;
      search?: string;
      page?: number;
      page_size?: number;
    }
  ) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v));
    });
    return trusteeRequest<TrusteeCentreReadinessResponse>(`/centres?${qs.toString()}`, token);
  },

  getMonitoring: (token: string, requestId?: number) =>
    trusteeRequest<TrusteeMonitoring>(
      `/monitoring${requestId ? `?request_id=${requestId}` : ''}`,
      token
    ),

  getAudit: (token: string, params?: { search?: string; outcome?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.outcome) qs.set('outcome', params.outcome);
    if (params?.limit) qs.set('limit', String(params.limit));
    const q = qs.toString();
    return trusteeRequest<TrusteeAuditRecord[]>(`/audit${q ? `?${q}` : ''}`, token);
  },

  getAlerts: (token: string, severity?: string) =>
    trusteeRequest<TrusteeSecurityAlert[]>(
      `/alerts${severity ? `?severity=${encodeURIComponent(severity)}` : ''}`,
      token
    ),

  getProfile: (token: string) => trusteeRequest<TrusteePortalProfile>('/profile', token),

  rotateKey: (token: string) =>
    trusteeRequest<TrusteePortalProfile>('/profile/rotate-key', token, { method: 'POST' }),

  revokeSelf: (token: string) =>
    trusteeRequest<TrusteePortalProfile>('/profile/revoke-self', token, { method: 'POST' }),
};
