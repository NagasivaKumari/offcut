# Offcut web app

Next.js 15 frontend for Offcut. See the [root README](../README.md) for setup, running and architecture.

| Command (run in this folder) | What it does |
|---|---|
| `pnpm install` | Install dependencies (`pnpm-lock.yaml` is the lockfile) |
| `pnpm dev` | Dev server on http://localhost:3000 (needs the engine on :8000) |
| `pnpm build` | Production build into `.next` |
| `pnpm test` | Vitest unit and component tests |
| `pnpm typecheck` | TypeScript check |
| `pnpm exec playwright install chromium` then `pnpm test:e2e` | Builds into `.next-e2e` and runs the browser tests of the full workflow |
| `pnpm test:lock` | Tests of the build lock (Node's built-in test runner) |

Every Next command runs through `scripts/next-locked.mjs`, which holds `.next.lock` (or `.next-e2e.lock` for the
browser tests) while Next runs. `next.config.ts` refuses to load without that lock's nonce, so a direct `next build`,
`next dev` or `next start`, and a direct `playwright test`, fail with "Run Next through pnpm build / dev / start /
test:e2e". A busy lock exits with code 75 at once. Diagnostics of every browser-test run are kept in
`test-results/e2e-diagnostics/`.

`pnpm test:e2e` refuses to run if port 3000 is in use, or if port 8000 is used by a program that is not the Offcut
engine. An Offcut engine already on port 8000 (identified by its `/api/health` answer) is reused. Another program is
never stopped or changed; free the port yourself.

### Removing a lock file by hand

The lock never removes these files itself, because it cannot tell a crashed run from one that is still working:

- `.next.lock` or `.next-e2e.lock` that cannot be read, or that names another host;
- `.next.lock.recovering` or `.next-e2e.lock.recovering`, left by a run that was killed while it recovered a stale
  lock. While it exists, recovery of that lock exits with code 75.

Remove one only when no Offcut build, server or test run can still be using it:

1. Read it: `Get-Content .next-e2e.lock.recovering` (or `cat`). Note `pid`, `hostname`, `command` and `started_utc`.
2. Check `hostname` against `hostname`. If it names another machine (a shared folder), check that machine first.
3. Check that no lock-holding process runs. Windows:
   `Get-CimInstance Win32_Process -Filter "Name='node.exe'" | Where-Object CommandLine -match 'next-locked|e2e\.mjs'`;
   macOS and Linux: `pgrep -af 'next-locked|e2e.mjs'`. Both must print nothing.
4. Check the recorded pid: `Get-Process -Id <pid>` (or `ps -p <pid>`). If no such process exists, it is gone. If one
   exists, it is the same process only if its start time (`(Get-Process -Id <pid>).StartTime`) is before
   `started_utc`; a later start means the pid was reused by another program. Do not stop that program.
5. Repeat step 3 a few seconds later. A recovery holds `.recovering` for milliseconds, so a guard that is still there,
   with no lock-holding process, is orphaned.
6. Remove only that file, for example `Remove-Item .next-e2e.lock.recovering`. Keep `.next*.lock.stale-*` files: they
   are the evidence of earlier recoveries.
7. Run the command again. It recovers a stale lock as usual and keeps it as `.stale-*`.

`/api/*` is proxied to the engine at `OFFCUT_API_URL` (default `http://localhost:8000`).
