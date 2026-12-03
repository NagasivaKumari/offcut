# Product architecture: design

- Shell: `components/shell/AppShell.tsx` (sidebar, mobile drawer, engine status, storage error banner). Shared UI in `components/ui/`.
- Data: `lib/data/OffcutProvider.tsx` opens the store once (`openOffcutStore()`, which runs migrations) and broadcasts changes to other tabs with `BroadcastChannel`. Hooks in `lib/hooks.ts` re-read after every write.
- API: `lib/api.ts` calls `/api/v2/*` and validates every response with runtime guards before it reaches the UI.
- Redirects in `next.config.ts`. Styles: one stylesheet, `app/globals.css`, plain CSS with design tokens.
