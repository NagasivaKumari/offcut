# Projects: design

- Types and pure logic: `frontend/lib/storage/projectTypes.ts` (`ProjectRecord`, `deriveStatus`, `isFabricable`, `staleReasons`, `layoutUsage`, `parseStoredProject`).
- Repository: `IdbProjectRepository` in `projectRepository.ts` (`list`, `get`, `save`, `patch`, `duplicate`, `delete`). Every write appends a history entry.
- `isFabricable` is true only when the stored placement placed every part and passed validation. Partial layouts are "Compatibility checked", never "Ready".
- Fabrication confirmation calls `scraps.consume(layoutUsage(check))`, which counts the physical pieces the layout actually uses.
