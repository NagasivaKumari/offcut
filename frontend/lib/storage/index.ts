/**
 * Single entry point to Offcut's browser storage. All user data (scraps,
 * photos, projects, activity, preferences) lives in one IndexedDB database
 * (see db.ts). Nothing else in the app reads or writes browser storage.
 */
export * from "./scrapTypes";
export * from "./db";
export * from "./imageValidation";
export * from "./scrapRepository";
export * from "./migration";
export * from "./projectTypes";
export * from "./projectRepository";
export * from "./activityRepository";
export * from "./preferences";
export * from "./proposalRepository";
export * from "./remnantTypes";
export * from "./remnantRepository";
export * from "./scrapLock";
export { LEGACY_STORAGE_KEY } from "./legacy";
export { INTERIM_KEYS, type InterimResult } from "./interimMigration";

import { IdbActivityRepository } from "./activityRepository";
import { openOffcutDb } from "./db";
import { migrateInterimData, type InterimResult } from "./interimMigration";
import { migrateLegacyScraps, type MigrationResult } from "./migration";
import { IdbPreferences } from "./preferences";
import { IdbProjectRepository } from "./projectRepository";
import { IdbProposalRepository } from "./proposalRepository";
import { IdbRemnantRepository } from "./remnantRepository";
import { IdbScrapRepository } from "./scrapRepository";

export interface OffcutStore {
  db: IDBDatabase;
  scraps: IdbScrapRepository;
  projects: IdbProjectRepository;
  activity: IdbActivityRepository;
  preferences: IdbPreferences;
  proposals: IdbProposalRepository;
  remnants: IdbRemnantRepository;
  migrations: { legacy: MigrationResult; interim: InterimResult };
}

/** Opens the database, runs the one-time migrations, and returns the repositories. */
export async function openOffcutStore(): Promise<OffcutStore> {
  const db = await openOffcutDb();
  const legacy = await migrateLegacyScraps(db);
  const interim = await migrateInterimData(db);
  const activity = new IdbActivityRepository(db);
  if (legacy.status === "migrated") {
    await activity.log("data_migrated", `Imported ${legacy.migrated} scrap(s) from the first prototype. Add their material and thickness.`, "/scraps");
  }
  if (interim.status === "migrated") {
    await activity.log("data_migrated", `Imported ${interim.scraps} scrap(s), ${interim.images} photo(s) and ${interim.projects} project(s) from an earlier version.`, "/scraps");
  }
  return {
    db,
    scraps: new IdbScrapRepository(db),
    projects: new IdbProjectRepository(db),
    activity,
    preferences: new IdbPreferences(db),
    proposals: new IdbProposalRepository(db),
    remnants: new IdbRemnantRepository(db),
    migrations: { legacy, interim },
  };
}
