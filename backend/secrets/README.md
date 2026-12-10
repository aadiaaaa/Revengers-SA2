# Ghost Paper 2.0 — Trustee Credentials Directory (`backend/secrets/`)

This directory stores **local development trustee credentials only** in `trustee_credentials.txt` (ignored by Git via `.gitignore`).

> **CRITICAL:** Production access tokens are **never** stored in plaintext on disk or in this directory. In production (`GHOST_PAPER_ENV=production`), only SHA-256 token hashes (`trustees.api_token_hash`) exist in PostgreSQL and credentials must be provisioned via a one-time secure delivery mechanism.

---

## 1. How to Generate All Five Trustee Credentials (Development)

Run the CLI from `backend/` using the project's virtual environment:

```powershell
cd D:\revengers\Revengers-SA2\backend
D:\revengers\Revengers-SA2\.venv\Scripts\python.exe -m app.dev_token --all-trustees
```

Or generate/retrieve an individual trustee credential (e.g., `TR-01` through `TR-05`):

```powershell
D:\revengers\Revengers-SA2\.venv\Scripts\python.exe -m app.dev_token --trustee TR-01
```

If a credential already exists for a trustee, re-running without `--regenerate` preserves the existing credential without overwriting it and ensures it is saved cleanly in `trustee_credentials.txt`.

---

## 2. Where Credentials Are Stored

- **Consolidated Developer Credentials File**:
  `backend/secrets/trustee_credentials.txt`
  Contains each trustee's:
  - Trustee ID (`TR-01` .. `TR-05`)
  - Trustee Designation (name & governance role)
  - Generated Access Token
  - Credential Generation Timestamp (UTC ISO-8601)
  - Credential Status (`Active` / `Revoked`)
- **Individual Backend Sync Files (Git-ignored)**:
  `backend/.keys/trustees/<TRUSTEE_CODE>.token`
- **File Permissions**: Both `backend/secrets/` and `trustee_credentials.txt` are restricted to the current local developer account (`icacls` owner-only ACLs on Windows; `chmod 0700`/`0600` on POSIX).

---

## 3. How to Authenticate Using Trustee Credentials

1. Open the Trustee Portal at `http://localhost:5173/trustee` (or click **Open Trustee Portal** in the Admin sidebar).
2. Select your Trustee Identity (`TR-01` through `TR-05`).
3. Paste the corresponding `Generated Access Token` from `backend/secrets/trustee_credentials.txt`.
4. Programmatic API requests must authenticate using `X-Trustee-Token: <token>` against `/api/trustee/*`.
   Trustee tokens are strictly blocked (`403 Forbidden`) from all Super Admin, question bank, paper detail, and centre unlock endpoints.

---

## 4. How to Revoke and Regenerate Credentials

### Revoke a Credential
- **Self-revocation (Trustee Portal)**: Visit **My Security Profile** (`/trustee/profile`) and select **Revoke My Trustee Credential**.
- **Backend / API**: Calling `revoke_trustee(...)` (or `POST /api/trustee/profile/revoke-self`) immediately marks the trustee `revoked` in PostgreSQL and updates `Credential Status: Revoked` in `backend/secrets/trustee_credentials.txt`. Revoked credentials are immediately rejected (`403`).

### Regenerate an Existing Development Credential
To replace an existing trustee token intentionally, pass `--regenerate` (prompts for confirmation, or add `--yes` for non-interactive scripts):

```powershell
D:\revengers\Revengers-SA2\.venv\Scripts\python.exe -m app.dev_token --trustee TR-01 --regenerate
```

Only the specified trustee's entry is updated; all other trustees in `trustee_credentials.txt` remain intact.

---

## 5. Security Precautions

- **Never commit** `backend/secrets/trustee_credentials.txt`, `backend/.keys/`, or `.env` files to Git/GitHub.
- **Never share** one trustee's access token with another trustee or with a Super Admin operator (`3-of-5` quorum relies on independent trustee identities).
- **Never log or expose** raw credentials in terminal screenshots, bug reports, application logs, or frontend API payloads.
- **Production Separation**: When `GHOST_PAPER_ENV=production`, `app.dev_token` refuses to create plaintext files. Use `issue_production_one_time_trustee_credential(db, trustee_code)` to hash a fresh CSPRNG token into `trustees.api_token_hash` and deliver the raw secret once out-of-band without disk persistence.
