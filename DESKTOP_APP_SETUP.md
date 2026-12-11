# VAYRON — Desktop App (Tauri 2) Setup

The desktop app wraps the existing React frontend (`frontend/`) in a Tauri 2 native window.
The FastAPI backend (`backend/`) runs separately and stays the source of truth.

```
frontend/            existing React + Vite app (unchanged UI)
frontend/src-tauri/  Rust/Tauri shell (window, CSP, navigation guard)
backend/             existing FastAPI (start it independently)
```

## Prerequisites (Windows)

1. **Node.js 20+** — https://nodejs.org
2. **Rust (stable, MSVC toolchain)** — https://rustup.rs
   ```powershell
   rustup default stable-x86_64-pc-windows-msvc
   ```
3. **Microsoft C++ Build Tools** ("Desktop development with C++" workload, incl. Windows SDK). Required to link Rust:
   ```powershell
   winget install Microsoft.VisualStudio.2022.BuildTools --override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
   ```
4. **WebView2 Runtime** — preinstalled on Windows 10/11.
5. Python environment for the backend (see `backend/README` / `requirements.txt`).

## Install

```powershell
cd frontend
npm install
```

## Start the backend

```powershell
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

CORS defaults now include the desktop origins (`http://tauri.localhost`, `tauri://localhost`).
If you set `CORS_ORIGINS` in `backend/.env`, include those two origins.

## Desktop development

```powershell
cd frontend
npm run desktop:dev
```

Starts Vite on :5173 and opens the native window. `/api` is proxied to `127.0.0.1:8000` as before.

## Production build

Run from **PowerShell or a "Developer PowerShell for VS"** — not Git Bash (Git Bash's `link` shadows the MSVC linker).

```powershell
cd frontend
npm run desktop:build
```

Output:
- `frontend/src-tauri/target/release/vayron.exe`
- `frontend/src-tauri/target/release/bundle/nsis/VAYRON_2.0.0_x64-setup.exe`
- `frontend/src-tauri/target/release/bundle/msi/VAYRON_2.0.0_x64_en-US.msi`

## Backend URL

Resolved in `frontend/src/lib/apiBase.ts`, in this order:
1. `localStorage["ghostpaper.apiBase"]` (runtime override, e.g. `http://10.0.0.5:8000/api`)
2. `VITE_API_BASE_URL` at build time (see `frontend/.env.example`)
3. Default: `/api` in browser/dev, `http://127.0.0.1:8000/api` in the packaged app.

The CSP allows `http://127.0.0.1:*`, `http://localhost:*` and any `https:` backend. A plain-http LAN backend needs its origin added to `connect-src` in `src-tauri/tauri.conf.json`.

## Security defaults

- Capabilities: `core:default` only — no filesystem, shell, or custom commands exposed to JS.
- Strict CSP (no inline/remote scripts).
- Navigation guard: the window can only load the app itself; external `http(s)`/`mailto` links open in the system browser.
- This phase does **not** lock down the OS (no kiosk mode, no app-switch prevention).

## Troubleshooting

| Symptom | Fix |
|---|---|
| `link: extra operand ...` | You're in Git Bash. Use PowerShell. |
| `linker link.exe not found` / "VS Code is not sufficient" | Install C++ Build Tools (step 3). |
| App shows backend offline | Start the backend on 127.0.0.1:8000; check CORS origins. |
| CORS error in packaged app | Add `http://tauri.localhost` to `CORS_ORIGINS`. |
| Blank window in dev | Ensure port 5173 is free; `npm run dev` must start. |
