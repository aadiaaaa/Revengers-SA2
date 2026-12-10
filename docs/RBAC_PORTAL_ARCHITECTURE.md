# Ghost Paper 2.0 — Role-Based Hierarchy & Multi-Portal Authentication

## 1. Six Independent Portal Roles

| Role Code | Portal Route | Provisioned By | Data Scope | Key Capabilities |
|---|---|---|---|---|
| `SUPER_ADMIN` | `/admin/*` | Initial secure bootstrap / Super Admin | Platform-wide (except trustee signing & student answers) | Manage users/roles/sessions, create centres/setters, configure exams, run Paper Factory, inspect global audit/incidents, manage Feature 2–4 custodianship |
| `EXAM_TRUSTEE` | `/trustee/*` | Controlled trustee provisioning (`TR-01`..`TR-05`) | Authorized release & audit scope | Inspect release requests, run Merkle/package verification, independently approve or reject (`3-of-5` quorum policy) |
| `SETTER` | `/setter/*` | `SUPER_ADMIN` | Own submitted questions (`setter_id`) | Directly create, view, edit, and retire own questions (zero academic review queue); blocked from peers' questions & papers |
| `CENTRE_ADMIN` | `/centre/*` | `SUPER_ADMIN` | Single assigned centre (`centre_id`) | Provision centre invigilators/students, manage exam sessions & devices, verify local encrypted packages, monitor sync/incidents |
| `INVIGILATOR` | `/invigilator/*` | `CENTRE_ADMIN` | Assigned centre/room (`centre_id`) | Monitor sessions, mark candidate attendance (`present`/`absent`/`flagged`), file room incidents; no answer keys or paper generation |
| `STUDENT` | `/student/*` | `CENTRE_ADMIN` | Own candidate assignment (`student_id`) | View assigned exam instructions & countdown timer, auto-save answers, final submit, inspect submission receipt; no `correct_option` exposure |

---

## 2. Default-Deny Permission & Isolation Model

- **Authentication**: Passwords hashed via `hashlib.scrypt` (`N=16384, r=8, p=1`, 16-byte CSPRNG salt). Sessions stored hashed (`SHA-256`) in `user_sessions` with expiration (`12h`), immediate revocation on logout or user suspension, and optional RFC 6238 TOTP MFA (`users.mfa_enabled`).
- **Role-Boundary Enforcement (`auth.py`)**:
  - Unauthenticated calls to `/api/questions`, `/api/papers`, `/api/factory/*`, `/api/admin/*`, `/api/setter/*`, `/api/centre/*`, `/api/invigilator/*`, `/api/student/*`, and `/api/trustee/*` return `401 Unauthorized`.
  - Authenticated session tokens attempting cross-role routes are blocked in `rbac_boundary_middleware` (`403 Forbidden`) and logged in `audit_logs (outcome='denied')`.
  - Resource-level checks enforce `setter_id` ownership in `/api/setter/*`, `centre_id` isolation in `/api/centre/*` and `/api/invigilator/*`, and `student_id` isolation in `/api/student/*`.
- **Trustee Approval Separation**: `EXAM_TRUSTEE` decisions require independently authenticated trustee accounts/keys and a server-enforced minimum of `3` valid distinct approvals out of `5` (`0/5`–`5/5`). Super Admins cannot forge or cast trustee approvals via `/api/trustee/*`.

---

## 3. Development Demo Credentials Policy

In development (`GHOST_PAPER_ENV=development`), startup (`seed_dev_rbac_accounts`) ensures **16 non-production accounts**:
- `1` Super Admin (`superadmin`)
- `5` Trustees (`trustee1` .. `trustee5`)
- `2` Setters (`setter1`, `setter2` bound to `SET-001`, `SET-002` / `SET-01`, `SET-02`)
- `2` Centre Administrators (`centre1` @ `CTR-001`, `centre2` @ `CTR-401`)
- `2` Invigilators (`invig1` @ `CTR-001`, `invig2` @ `CTR-401`)
- `4` Students (`student1`, `student2` @ `CTR-001`; `student3`, `student4` @ `CTR-401`)

All local development credentials are written strictly to the Git-ignored inventory `backend/secrets/dev_portal_accounts.txt`. In production (`GHOST_PAPER_ENV=production`), `seed_dev_rbac_accounts` is disabled and returns `None`.
