# VAYRON — Four-Laptop LAN Demo (Online + Offline Centres)

| Laptop | Role | Runs | Port |
|---|---|---|---|
| 1 | Central server + Super Admin (+ Trustee portal) | FastAPI + local PostgreSQL (127.0.0.1 only) + desktop app | 8000 |
| 2 | Student | Desktop app only | — |
| 3 | Online centre | Centre relay (+ desktop app for Centre Admin / Invigilator, pointed at Laptop 1) | 8100 |
| 4 | Offline centre | Offline centre node (local SQLite, no PostgreSQL) | 8200 |

**How it fits together**
- **Online centre:** the student's requests go Student → Laptop 3 relay → Laptop 1. The relay forwards only `/api/auth/*`, `/api/student/*` and `/api/health`. Laptop 1 stays the source of truth for everything.
- **Offline centre:** Laptop 4 is provisioned while it's connected. Laptop 1 sends an encrypted advance package plus K_c, and that bundle is encrypted to Laptop 4's X25519 key, using requests signed with the device's Ed25519 key. Laptop 4 then unlocks the paper locally with the **trustee-authorized (3-of-5) ≤200-byte capsule**. It serves the exam with no central connection, and afterwards syncs hash-chained, device-signed records back.

## 0. One-time setup

**Every laptop**
- Copy the repo, e.g. to `C:\GhostPaper`.
- Copy `frontend\src-tauri\target\release\vayron.exe` to each laptop that needs the UI.

**Laptops 1, 3 and 4** (they need Python 3.12):
```powershell
cd C:\GhostPaper\deploy\lan; .\setup-python.ps1
```

**Laptop 1** also needs the database and dev accounts. If the backend has run before, these already exist.

**Find the IP address** (on Laptop 1, also on 3 and 4):
```powershell
.\show-ip.ps1
```

**Firewall** (elevated PowerShell). The firewall stays on: each rule opens one port inbound, Private profile, LocalSubnet only.

| Laptop | Command |
|---|---|
| 1 | `.\firewall.ps1 -Action Add -Port 8000 -SetPrivate` |
| 3 | `.\firewall.ps1 -Action Add -Port 8100 -SetPrivate` |
| 4 | `.\firewall.ps1 -Action Add -Port 8200 -SetPrivate` |
| 2 | Nothing. It only makes outbound connections. |

Remove the rules after the demo with `-Action Remove -Port <port>`.

PostgreSQL is never opened. It listens on 127.0.0.1 with a random port, inside `pgserver`.

**Desktop app first launch.** On first launch the app asks which server to use. It never silently defaults to localhost. You can change it later with **Change** on the bottom-right connection badge; you can't change it while an exam is locked.

| Laptop | Address to enter |
|---|---|
| 1 | "This computer is the central server" (`127.0.0.1:8000`) |
| 3 (staff UI) | `<L1-IP>:8000` |
| 2, online run | `<L3-IP>:8100` (badge shows *Online centre CTR-xxx*) |
| 2, offline run | `<L4-IP>:8200` (badge shows *Offline centre CTR-xxx*) |

**Check connectivity** from any laptop:
```powershell
.\check-server.ps1 <ip>:<port>
```

## 1. Start services

**Laptop 1:**
```powershell
cd C:\GhostPaper\deploy\lan; .\start-central-server.ps1 -Port 8000
```

**Laptop 3** (prompts for the centre admin of the ONLINE centre):
```powershell
cd C:\GhostPaper\deploy\lan; .\start-online-centre.ps1 -CentralServer <L1-IP>:8000
```

Laptop 4 is set up in Run B.

## Run A — Online centre

1. **Laptop 1, Super Admin:** prepare the exam, paper and session as usual. Assign the student to a session at the **online** centre.
2. **Trustees on Laptop 1:** 3 of the 5 trustees each sign in with **their own** trustee identity and approve the release request. The centre admin can't approve it.
3. **Laptop 1, Super Admin → Release Control:** authorize the release. The online centre receives it through the existing online release flow.
4. **Laptop 3:**
   - Desktop app pointed at `<L1-IP>:8000`.
   - Centre Admin → *Readiness & History*: check that the session shows READY.
   - Invigilator → *Exam Control*: **Start**.
5. **Laptop 2:**
   - Point the app at `<L3-IP>:8100`, sign in as the student, start the exam, answer and submit.
   - To test an interruption, stop the relay briefly. Answers are kept on Laptop 2, and the badge turns red. Start the relay again and the answers sync on retry.
6. **Laptop 3 / Laptop 1:** the submission, the incidents (Invigilator → Incidents / Exam Control timeline) and the audit trail are all recorded **centrally**.

## Run B — Offline centre

### B1. Provision Laptop 4 (connected to the LAN)

1. **Laptop 4:** create the device key.
   ```powershell
   cd C:\GhostPaper\deploy\lan; .\offline-centre.ps1 init
   ```
   This writes `backend\.centre_node\device_public_key.pem`.
2. **Laptop 1, Super Admin → VAYRON Sentinel → Enroll device:**
   - centre = the **offline** centre
   - paste the PEM
   - note the returned **device UID**
3. **Laptop 1, Super Admin → Release Control:** **Provision Centre K_c** for the exam. This writes the encrypted advance package and K_c for the offline centre.
4. **Laptop 4:** download the encrypted bundle (it asks for the offline centre's admin login).
   ```powershell
   .\offline-centre.ps1 provision -Server <L1-IP>:8000 -ExamId <exam id> -DeviceUid <device uid>
   ```
   The output must show `signature_ok`, `centre_bound` and `hash_ok` = true for each package.
5. **Trustees on Laptop 1:** give 3-of-5 approvals. Then **Super Admin → Release Control → Issue SMS Capsules**.
   - The SMS provider is **mock / simulated**: no real SMS is sent.
   - The capsule (≤200 bytes, shown as base64url or SMS segments) appears in Release Control and in Centre Admin → *Sentinel / capsules*. Copy it over by hand; that is the simulated SMS channel.

### B2. Disconnect Laptop 4 from Laptop 1

- Unplug or disconnect Laptop 4 from the central network.
- Keep **only** a local network between Laptop 4 and Laptop 2: a separate switch, a travel router with no uplink, or a Windows mobile hotspot on Laptop 4.
- Check from Laptop 4 that `.\check-server.ps1 <L1-IP>:8000` now **fails**.

### B3. Conduct the exam with no central connectivity (Laptop 4)

1. Unlock. Paste the capsule; it needs the centre admin AND the invigilator logins.
   ```powershell
   .\offline-centre.ps1 unlock
   ```
   The local checks are: Ed25519 signature, centre binding, package hash binding, manifest signature, epoch anti-rollback, clock-rollback floor, validity window, replay, and the AES-GCM unwrap K_c → K_p → paper.
2. Open the session (invigilator login):
   ```powershell
   .\offline-centre.ps1 control open
   ```
   `pause`, `resume` and `end` work the same way.
3. Start serving:
   ```powershell
   .\offline-centre.ps1 serve -Port 8200
   ```
4. **Laptop 2:**
   - Point the app at `<L4-IP>:8200`; the badge shows *Offline centre …*.
   - Sign in as the **same student**, take the exam (lockdown and autosave are active) and submit.
5. **Laptop 4:** check that answers, lockdown events, unlock and staff actions are stored locally in a hash chain.
   ```powershell
   .\offline-centre.ps1 status
   ```

### B4. Reconnect and reconcile

1. Reconnect Laptop 4 to Laptop 1's LAN.
2. Sync:
   ```powershell
   .\offline-centre.ps1 sync -Server <L1-IP>:8000
   ```
   - The batches are signed with the device's Ed25519 key, with a timestamp and a single-use nonce.
   - The server re-verifies every record hash in the chain and checks centre binding.
   - Already-synced records come back as `duplicate` and are not applied twice.
   - The Sentinel `operational_unlock` events sync through the existing Sentinel pipeline.
3. Run `sync` again. It should report nothing pending: no duplicates are created.
4. **Laptop 1:**
   - The student's assignment is SUBMITTED with the offline answers.
   - Offline lockdown events show as incidents (`OFF-…`).
   - Audit log entries are `offline_record_synced`.

## Ports

| Port | Laptop | Purpose | Firewall |
|---|---|---|---|
| 8000/TCP | 1 | Central API | Private + LocalSubnet |
| 8100/TCP | 3 | Online centre relay | Private + LocalSubnet |
| 8200/TCP | 4 | Offline centre node | Private + LocalSubnet |
| PostgreSQL | 1 | 127.0.0.1 only | none (not exposed) |

## Troubleshooting

| Symptom | Fix |
|---|---|
| Badge says "Server unreachable" | Run `check-server.ps1` from that laptop. Check the IP, that the service is running, the firewall rule, and that the network is **Private**. |
| Provision returns 401 "Unregistered Sentinel device" | Enroll the PEM in Sentinel and use the returned device UID. |
| Provision returns 409 "no advance provisioning" | Run Release Control → Provision Centre K_c for the exam. |
| Provision returns 401 "timestamp outside skew window" | The clocks on Laptop 1 and Laptop 4 must agree within a few minutes. |
| Unlock says "Capsule is not valid yet / expired" | The capsule validity window or the laptop clock is off. |
| Unlock says "Replayed release capsule" | Each capsule unlocks once. |
| Sync shows `rejected` | The record failed hash or centre-binding verification. It is not applied, and its status is recorded locally. |
