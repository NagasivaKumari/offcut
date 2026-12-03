# Scrap inventory: design

- Types and validation: `frontend/lib/storage/scrapTypes.ts` (`ScrapRecord`, `ScrapInput`, `validateScrapInput`, `parseStoredScrap`).
- Repository: `IdbScrapRepository` in `frontend/lib/storage/scrapRepository.ts`. Methods: `list`, `get`, `create`, `update`, `delete`, `getImage`, `setImage`, `removeImage`, `consume`. Errors are `StorageError` with a code (`quota`, `not_found`, `validation`, `invalid_image`, ...).
- A scrap and its image row are written or deleted in one transaction, so a deleted scrap never leaves an orphaned photo.
- Image checks: `frontend/lib/storage/imageValidation.ts` (magic bytes, extension and declared type must agree).
- Schema-2 fields `description` and `used_quantity` are optional on read; schema-1 rows get `""` and `0`.
- Migrations (`migration.ts`, `interimMigration.ts`): legacy `offcut_scraps_v1` and the interim localStorage build are imported once, in one transaction each, flagged in `meta`. Source data is never modified. Legacy thickness is left `null` (never recorded).
- UI: `app/scraps/page.tsx`, `app/scraps/[id]/page.tsx`, `components/scraps/*`.
