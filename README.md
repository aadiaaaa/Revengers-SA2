# Ghost Paper 2.0 — Feature 1: Question Bank & Paper Factory

Constraint-aware examination question bank and multi-centre paper generation platform built with **FastAPI**, **PostgreSQL**, **SQLAlchemy 2.0**, **Alembic**, **NumPy**, and **React + TypeScript + Tailwind CSS**.

## Implemented Capabilities

- **Question Bank Management**: Full CRUD, SHA-256 stem deduplication, difficulty/status/topic/setter filtering, sorting, pagination, and CSV/JSON bulk import.
- **Topic & Setter Management**: Manage syllabus topics (10), question setters (40), and per-topic/per-setter inventory metrics.
- **Examination Configuration & Validation**: Configure examination blueprints (90 questions, 9/topic, max 6/setter, 1 mark/question = 90 marks, 500 centres, difficulty targets) with pre-flight feasibility validation.
- **Constraint-Aware Paper Factory**: Combinatorial optimization engine using bounded Iterative Proportional Fitting (IPF) difficulty allocation, least-used question balancing, quadratic pairwise overlap minimization, intra-topic swap repair, and canonical SHA-256 paper uniqueness enforcement.
- **Centre-Wise Paper Explorer & Detail Audit**: Inspect all 500 centre-assigned papers, topic breakdown matrices, setter representation audits, nearest-neighbor overlap reports, and ordered 90-question ledgers.

## Database & Migrations

PostgreSQL schema (`backend/alembic/versions/001_initial_schema.py`) defines 8 relational tables with foreign keys, check constraints, and unique constraints:
`topics`, `setters`, `questions`, `exams`, `centres`, `generation_jobs`, `papers`, `paper_questions`.

By default, if `DATABASE_URL` is not set in `backend/.env`, the backend starts a persistent local PostgreSQL cluster via `pgserver` under `backend/.pgdata`. You can also point `DATABASE_URL` to an external PostgreSQL 16 instance (see `docker-compose.yml`).

## Running the Application

### 1. Backend (FastAPI + PostgreSQL)

```powershell
cd D:\revengers\Revengers-SA2\backend
D:\revengers\Revengers-SA2\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 2. Frontend (React + Vite)

```powershell
cd D:\revengers\Revengers-SA2\frontend
npm run dev
```

Open `http://localhost:5173`. If the bank is empty, click **Load Benchmark Bank (3,000 Q)** on the Overview page (or `POST /api/factory/seed-benchmark`), then run **Paper Factory** to generate 500 centre papers.

### 3. Automated Tests

```powershell
cd D:\revengers\Revengers-SA2\backend
D:\revengers\Revengers-SA2\.venv\Scripts\python.exe -m pytest -v -s
```