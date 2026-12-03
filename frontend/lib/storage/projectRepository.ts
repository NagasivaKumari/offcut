/** Project repository backed by the `projects` store of the Offcut IndexedDB database. */

import { STORE_PROJECTS, StorageError, reqToPromise, toStorageError, txDone } from "./db";
import {
  NOTES_MAX, parseStoredProject, validateProjectName, type ProjectDraft, type ProjectRecord,
} from "./projectTypes";

export interface ProjectList { projects: ProjectRecord[]; invalid_count: number }

export class IdbProjectRepository {
  constructor(
    private readonly db: IDBDatabase,
    private readonly now: () => Date = () => new Date(),
    private readonly makeId: () => string = () => crypto.randomUUID(),
  ) {}

  async list(): Promise<ProjectList> {
    try {
      const tx = this.db.transaction(STORE_PROJECTS, "readonly");
      const rows = await reqToPromise(tx.objectStore(STORE_PROJECTS).getAll());
      const projects: ProjectRecord[] = [];
      let invalid = 0;
      for (const row of rows) {
        const p = parseStoredProject(row);
        if (p) projects.push(p);
        else invalid++;
      }
      projects.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
      return { projects, invalid_count: invalid };
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async get(id: string): Promise<ProjectRecord | null> {
    try {
      const tx = this.db.transaction(STORE_PROJECTS, "readonly");
      return parseStoredProject(await reqToPromise(tx.objectStore(STORE_PROJECTS).get(id)));
    } catch (e) {
      throw toStorageError(e);
    }
  }

  /** Creates a project (id null) or updates an existing one, appending a history entry. */
  async save(id: string | null, draft: ProjectDraft, historyText: string): Promise<ProjectRecord> {
    const nameErr = validateProjectName(draft.name);
    if (nameErr) throw new StorageError("validation", nameErr, { name: nameErr });
    if (draft.notes.length > NOTES_MAX) throw new StorageError("validation", `Notes must be at most ${NOTES_MAX} characters.`);
    const ts = this.now().toISOString();
    const clean = { ...draft, name: draft.name.trim(), notes: draft.notes.trim() };
    if (id === null) {
      const record: ProjectRecord = {
        ...clean,
        id: this.makeId(),
        fabrication_started_at: null,
        completed_at: null,
        consumed: [],
        history: [{ at: ts, text: historyText }],
        created_at: ts,
        updated_at: ts,
      };
      await this.put(record, "add");
      return record;
    }
    return this.patch(id, clean, historyText);
  }

  async patch(id: string, patch: Partial<ProjectRecord>, historyText: string): Promise<ProjectRecord> {
    try {
      const tx = this.db.transaction(STORE_PROJECTS, "readwrite");
      const store = tx.objectStore(STORE_PROJECTS);
      const done = txDone(tx);
      const existing = parseStoredProject(await reqToPromise(store.get(id)));
      if (!existing) {
        tx.abort();
        await done.catch(() => undefined);
        throw new StorageError("not_found", "This project no longer exists.");
      }
      const ts = this.now().toISOString();
      const next: ProjectRecord = {
        ...existing,
        ...patch,
        id: existing.id,
        created_at: existing.created_at,
        updated_at: ts,
        history: [...existing.history, { at: ts, text: historyText }],
      };
      store.put(next);
      await done;
      return next;
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async duplicate(id: string): Promise<ProjectRecord> {
    const src = await this.get(id);
    if (!src) throw new StorageError("not_found", "This project no longer exists.");
    return this.save(null, {
      name: `${src.name} (copy)`.slice(0, 80),
      notes: src.notes,
      design_id: src.design_id,
      scrap_ids: [...src.scrap_ids],
      settings: { ...src.settings, rotations: [...src.settings.rotations] },
      check: src.check,
    }, `Duplicated from “${src.name}”`);
  }

  async delete(id: string): Promise<void> {
    try {
      const tx = this.db.transaction(STORE_PROJECTS, "readwrite");
      tx.objectStore(STORE_PROJECTS).delete(id);
      await txDone(tx);
    } catch (e) {
      throw toStorageError(e);
    }
  }

  private async put(record: ProjectRecord, mode: "add" | "put"): Promise<void> {
    try {
      const tx = this.db.transaction(STORE_PROJECTS, "readwrite");
      const store = tx.objectStore(STORE_PROJECTS);
      if (mode === "add") store.add(record);
      else store.put(record);
      await txDone(tx);
    } catch (e) {
      throw toStorageError(e);
    }
  }
}
