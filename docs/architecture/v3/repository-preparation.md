# M00 — repository preparation and freeze

## Evidence available for this delivery
Inspected supplied `banking-assistant-core(3).zip` (pre-phase-8 baseline) and phase-8 ZIP manifest, main entry point and requirements; subsequent fix ZIPs are present but current local application/commit state is unknown. The phase-8 archive is not a full tree and its patch includes deletions. Do not reconstruct or overwrite the user's current V2 from old archives. No source modifications in M00. Observed entry point app/main.py, package app/v2, static/v2.html and associated JS/CSS, requirements.txt, AGENTS.md, docs/architecture and tests. Phase-8 main uses NIUSHA_V2_ENABLED and app.main:app, root redirects /v2 per manifest. Dependencies include FastAPI, Pydantic, Uvicorn, pytest, httpx, python-dotenv, Hazm. Verify exact installed versions and local startup procedure before M01. No new dependencies in M00.

## Git procedure (owner on actual repository)
Before extracting docs, run `git status --short`, `git branch --show-current`, `git log -1 --oneline`, `git rev-parse HEAD`, `git tag --list v2-frozen`, `git branch --list feature/niusha-v3`. Inspect and commit any desired outstanding V2 files explicitly; never add secrets or generated diagnostics. Do not tag a dirty or unverified baseline. Run baseline smoke checks (testing-strategy.md). If tag/branch exists, inspect rather than overwrite. Once correct clean baseline approved:

```bash
git tag -a v2-frozen -m "Freeze Niusha V2 architecture"
git switch -c feature/niusha-v3
```

Extract M00 ZIP at repository root; only docs/architecture/v3 files. Review `git status --short` and `git diff --stat` (untracked files require staging before diff). Then:

```bash
git add docs/architecture/v3/
git diff --cached --stat
git diff --cached --name-only
git commit -m "docs(v3): establish architecture baseline and implementation roadmap"
git diff --name-status v2-frozen HEAD
```

Expected: only new documentation paths in final diff. Never force-move tag, reset branch or delete V2 files. If baseline already tagged, verify SHA with `git rev-list -n 1 v2-frozen` before proceeding. Keep existing env/settings; do not include .env in shared ZIP. Provide current sanitized full source archive (exclude .git, virtualenvs, secrets, caches and customer logs) before M01, and report baseline SHA/status and any baseline test failures. Exact V3 wiring, dependency/migration choices determined from current source at M01/M02.

## M00 acceptance record
- [x] Architecture baseline documentation prepared (consolidated, not verbatim).
- [x] No V2 executable changes in deliverable.
- [ ] Actual local V2 baseline and clean Git state verified by owner.
- [ ] V2 baseline smoke and regression results recorded.
- [ ] Git freeze tag and V3 branch created/verified by owner.
- [ ] Docs reviewed and committed by owner.
- [ ] Current sanitized source supplied for M01.

No local repository commands, real model or tests executed by assistant for this documentation-only delivery. M00 remains pending acceptance. Earlier phase 1–3 design details are consolidated from available conversation context; verify against full original decision records if exact wording is required.
