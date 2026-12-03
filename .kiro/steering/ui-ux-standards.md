---
inclusion: fileMatch
fileMatchPattern: "frontend/**/*.{ts,tsx,css}"
---
# UI and UX standards

- Direction: industrial design meets modern SaaS. Neutral warm greys, one accent, kraft-brown reserved for material. System font stack, monospace for dimensions.
- Layout: sidebar navigation on desktop (>=1024px), top bar with drawer or bottom navigation on mobile. Eight sections: Dashboard, My Materials, Design Library, Workspace, Projects, Fabrication, Documentation, Settings. Every link goes to a working page.
- Avoid heavy gradients, large rounded cards, decorative charts, random animation.
- Accessibility: semantic landmarks, visible focus rings, labels on all inputs, `aria-live` for validation results, colour never the only signal, 4.5:1 text contrast, keyboard operable.
- Every view has loading, error and empty states with a next action.
- Geometry views render backend data only. Never hand-draw an illustration that looks like a layout result.
- Label status clearly: Implemented, Experimental, Planned. Show the limitations notice where results are shown.
- Default unit mm.