# Workspace: design

- `components/workspace/Workspace.tsx` holds the step state. Inputs (design, materials payload, settings) are serialised into a key; the engine is called (debounced 350 ms) whenever the key changes and the user is on step 3 or later.
- Materials sent to the engine come from `lib/materials.ts`: only available pieces, at most as many copies as the design has parts, within the backend limit of 50 sheets.
- URL parameters: `?project=`, `?design=`, `?scraps=a,b` (used by Design and Scrap detail pages).
- Components: `MaterialPicker`, `SettingsForm`, `CompatibilityPanel`, `LayoutResults`, `LayoutCanvas`. `LayoutCanvas` takes a placement result only and has no fallback drawing.
