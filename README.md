# Ghost Paper 2.0

Constraint-aware examination question bank, paper factory, cryptographic packaging, Merkle assignment registry, and 3-of-5 trustee release platform built with **FastAPI**, **PostgreSQL**, **SQLAlchemy 2.0**, **Alembic**, **NumPy**, and **React + TypeScript + Tailwind CSS**.

## Implemented Features (1–4)

1. **Question Bank & Paper Factory**: 3,000 questions, 10 topics, 40 setters, 500 centres, constraint-aware optimization (90 questions/paper, 9/topic, max 6/setter), difficulty balancing, overlap minimization, and canonical SHA-256 uniqueness.
2. **Cryptographic Paper Protection**: AES-256-GCM independent question/answer-key encryption, HKDF-SHA256 centre-specific key derivation, SHA-256 integrity hashes, and Ed25519 manifest signatures.
3. **Merkle Tree Assignment Registry**: Deterministic 500-leaf Merkle tree, O(log N) inclusion proofs, immutable versioned snapshots, and Ed25519 signed root commitments archived independently of PostgreSQL.
4. **Trustee Release & Offline Centre Unlocking**: 3-of-5 independent Ed25519 trustee approvals, 178-byte compact binary release tokens, X25519 + HKDF-SHA256 + AES-256-GCM centre key wrapping, and fail-closed offline/online centre unlocking with persistent replay protection.

## Security & Secret Management (Zero-Config Local Dev / Fail-Closed Prod)

- **Zero hardcoded secrets**: No master secrets, admin tokens, or private keys exist in source code or Git.
- **Development mode (`GHOST_PAPER_ENV=development`, default)**: If `GHOST_PAPER_MASTER_SECRET`, `GHOST_PAPER_ADMIN_TOKEN`, or Ed25519 keys are not set in `backend/.env`, the backend generates cryptographically random secrets on first startup and persists them in ignored files under `backend/.keys/` (`dev_master_secret.key`, `dev_admin_token.txt`, `ed25519_*.pem`). Secrets and private keys are **never** printed to server logs.
- **Production mode (`GHOST_PAPER_ENV=production`)**: Startup aborts immediately unless `GHOST_PAPER_MASTER_SECRET`, `GHOST_PAPER_ADMIN_TOKEN`, `GHOST_PAPER_SIGNING_PRIVATE_KEY_PEM`, `GHOST_PAPER_REGISTRY_SIGNING_PRIVATE_KEY_PEM`, and `GHOST_PAPER_RELEASE_AUTHORITY_PRIVATE_KEY_PEM` are explicitly configured.

## Running on Windows (Teammate Setup From Fresh Clone)

### 1. Clone & Install Dependencies

```powershell
git clone https://github.com/aadiaaaa/Revengers-SA2
cd Revengers-SA2

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

cd frontend
npm install
cd ..
```

No `.env` file is required for local development.

### 2. Start the Backend (PostgreSQL + Alembic + FastAPI)

```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On startup, the backend automatically initializes PostgreSQL (`backend/.pgdata`), applies Alembic migrations (`001` → `004`), and creates per-machine dev keys/tokens inside `backend/.keys/`.

### 3. Start the Frontend

In a second PowerShell window:

```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173`. Click **Load Benchmark Bank (3,000 Q)** on the Overview page, then generate 500 papers in **Paper Factory** and proceed through **Encrypted Packages**, **Merkle Registry**, and **Release Control**.

### 4. Retrieve Your Local Dev Custodian Admin Token

For administrative actions in **Merkle Registry** and **Release Control**, read your locally generated dev token (without printing it in server logs):

```powershell
cd backend
..\.venv\Scripts\python.exe -m app.dev_token
```

Or read the file directly:

```powershell
Get-Content backend\.keys\dev_admin_token.txt
```

Alternatively, copy `backend\.env.example` to `backend\.env` and specify your own `GHOST_PAPER_ADMIN_TOKEN` and `GHOST_PAPER_MASTER_SECRET`.

### 5. Run Automated Tests

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -v -s
```


Or read the file directly:

```powershell
Get-Content backend\.keys\dev_admin_token.txt
```

Alternatively, copy `backend\.env.example` to `backend\.env` and specify your own `GHOST_PAPER_ADMIN_TOKEN` and `GHOST_PAPER_MASTER_SECRET`.

### 5. Run Automated Tests

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -v -s
```