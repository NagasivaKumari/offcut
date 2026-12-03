/**
 * Validation for user-uploaded scrap images. The declared MIME type and file
 * extension are not trusted: the leading bytes (magic numbers) must match too.
 *
 * Images are reference photos only. Nothing here, or elsewhere, derives
 * dimensions or thickness from an image.
 */
import { IMAGE_MIMES, type ImageMime } from "./scrapTypes";

export const MAX_IMAGE_BYTES = 5 * 1024 * 1024; // 5 MiB

const EXTENSIONS: Record<ImageMime, readonly string[]> = {
  "image/jpeg": [".jpg", ".jpeg"],
  "image/png": [".png"],
  "image/webp": [".webp"],
};

export type ImageCheck = { ok: true; mime: ImageMime } | { ok: false; message: string };

function startsWith(bytes: Uint8Array, sig: readonly number[], offset = 0): boolean {
  return sig.every((b, i) => bytes[offset + i] === b);
}

/** Detects JPEG, PNG or WebP from the first 12 bytes. Returns null for anything else. */
export function sniffImageMime(head: Uint8Array): ImageMime | null {
  if (head.length >= 3 && startsWith(head, [0xff, 0xd8, 0xff])) return "image/jpeg";
  if (head.length >= 8 && startsWith(head, [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])) return "image/png";
  if (head.length >= 12 && startsWith(head, [0x52, 0x49, 0x46, 0x46]) && startsWith(head, [0x57, 0x45, 0x42, 0x50], 8))
    return "image/webp";
  return null;
}

export async function validateImageFile(file: File): Promise<ImageCheck> {
  if (file.size === 0) return { ok: false, message: "The file is empty." };
  if (file.size > MAX_IMAGE_BYTES) {
    return { ok: false, message: `The image is larger than ${MAX_IMAGE_BYTES / (1024 * 1024)} MB.` };
  }
  const lower = file.name.toLowerCase();
  const allowedExt = IMAGE_MIMES.flatMap((m) => EXTENSIONS[m]);
  if (!allowedExt.some((ext) => lower.endsWith(ext))) {
    return { ok: false, message: "Unsupported file type. Use JPG, JPEG, PNG or WebP." };
  }
  let head: Uint8Array;
  try {
    head = new Uint8Array(await file.slice(0, 12).arrayBuffer());
  } catch {
    return { ok: false, message: "The file could not be read." };
  }
  const sniffed = sniffImageMime(head);
  if (!sniffed) return { ok: false, message: "The file content is not a JPG, PNG or WebP image." };
  if (!EXTENSIONS[sniffed].some((ext) => lower.endsWith(ext))) {
    return { ok: false, message: `The file extension does not match its content (${sniffed}).` };
  }
  if (file.type && file.type !== sniffed) {
    return { ok: false, message: `The declared type ${file.type} does not match the file content (${sniffed}).` };
  }
  return { ok: true, mime: sniffed };
}
