export type LiveState = 'LIVE' | 'LAST_KNOWN' | 'NEVER_CONNECTED';

export interface OpsClientDevice {
  kind: 'client';
  device_id: string;
  hostname: string | null;
  app: string;
  role: string;
  centre_code: string | null;
  via_centre_relay: string | null;
  ip: string | null;
  user: { username: string; full_name: string; role: string };
  status: LiveState;
  last_seen_at: string;
  seconds_since_seen: number;
  exam: { exam_code: string; session_code: string; session_status: string; submission_status: string; seat: string } | null;
  route: string | null;
}

export interface OpsCentreNode {
  kind: 'centre_node';
  device_id: string;
  device_code: string;
  hostname: string;
  centre_code: string | null;
  centre_mode: string | null;
  registration_status: string;
  health_status: string;
  status: LiveState;
  last_heartbeat_at: string | null;
  last_sync_at: string | null;
  last_contact_at: string | null;
  sentinel_backlog_reported: number;
  last_exam_sync: {
    at: string;
    accepted?: number;
    duplicate?: number;
    rejected?: number;
    pending_before?: number | null;
    rejected_reasons?: Record<string, number>;
  } | null;
}

export interface OperationsMonitor {
  generated_at: string;
  live_window_seconds: number;
  node_live_window_seconds: number;
  devices: OpsClientDevice[];
  centre_nodes: OpsCentreNode[];
  logins: Array<{ at: string; action: string; username: string; role: string; centre_code: string | null; outcome: string; ip: string | null }>;
  failed_logins: Array<{ identifier: string; attempts_15m: number; last_at: string; flagged: boolean }>;
  exams: Array<{ exam_code: string; title: string; exam_status: string; release_status: string; release_request: string | null; sessions: Record<string, number>; candidates: Record<string, number> }>;
  live_sessions: Array<{ session_code: string; title: string; status: string; centre_code: string | null; room: string; candidates: Record<string, number> }>;
  incidents: Array<{ at: string; code: string; severity: string; category: string; title: string; status: string; centre_code: string | null; offline_origin: boolean }>;
  timeline: Array<{ at: string; action: string; actor: string; role: string; centre_code: string | null; outcome: string; source: 'live' | 'offline_sync'; summary: string }>;
}
