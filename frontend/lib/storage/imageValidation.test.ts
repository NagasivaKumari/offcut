import { describe, expect, it } from "vitest";
import { MAX_IMAGE_BYTES, sniffImageMime, validateImageFile } from "./imageValidation";

const JPEG = [0xff, 0xd8, 0xff, 0xe0, 0, 0x10, 0x4a, 0x46, 0x49, 0x46, 0, 1];
const PNG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0x0d];
const WEBP = [0x52, 0x49, 0x46, 0x46, 0x24, 0, 0, 0, 0x57, 0x45, 0x42, 0x50];

function file(bytes: number[], name: string, type: string, pad = 0): File {
  return new File([new Uint8Array([...bytes, ...new Array(pad).fill(0)])], name, { type });
}

describe("sniffImageMime", () => {
  it("detects the three supported formats", () => {
    expect(sniffImageMime(new Uint8Array(JPEG))).toBe("image/jpeg");
    expect(sniffImageMime(new Uint8Array(PNG))).toBe("image/png");
    expect(sniffImageMime(new Uint8Array(WEBP))).toBe("image/webp");
  });

  it("rejects GIF, RIFF-but-not-WebP and short input", () => {
    expect(sniffImageMime(new Uint8Array([0x47, 0x49, 0x46, 0x38, 0x39, 0x61, 0, 0, 0, 0, 0, 0]))).toBeNull();
    expect(sniffImageMime(new Uint8Array([0x52, 0x49, 0x46, 0x46, 0, 0, 0, 0, 0x57, 0x41, 0x56, 0x45]))).toBeNull();
    expect(sniffImageMime(new Uint8Array([0xff, 0xd8]))).toBeNull();
  });
});

describe("validateImageFile", () => {
  it("accepts valid JPG, JPEG, PNG and WebP files", async () => {
    expect(await validateImageFile(file(JPEG, "a.jpg", "image/jpeg"))).toEqual({ ok: true, mime: "image/jpeg" });
    expect(await validateImageFile(file(JPEG, "a.JPEG", "image/jpeg"))).toEqual({ ok: true, mime: "image/jpeg" });
    expect(await validateImageFile(file(PNG, "a.png", "image/png"))).toEqual({ ok: true, mime: "image/png" });
    expect(await validateImageFile(file(WEBP, "a.webp", "image/webp"))).toEqual({ ok: true, mime: "image/webp" });
  });

  it("accepts a file whose browser-reported type is empty", async () => {
    expect((await validateImageFile(file(PNG, "a.png", ""))).ok).toBe(true);
  });

  it("rejects an empty file", async () => {
    const r = await validateImageFile(new File([], "a.png", { type: "image/png" }));
    expect(r.ok).toBe(false);
  });

  it("rejects files over the size limit", async () => {
    const r = await validateImageFile(file(PNG, "big.png", "image/png", MAX_IMAGE_BYTES));
    expect(r).toMatchObject({ ok: false });
    expect((r as { message: string }).message).toMatch(/larger than 5 MB/);
  });

  it("accepts a file exactly at the size limit", async () => {
    const r = await validateImageFile(file(PNG, "ok.png", "image/png", MAX_IMAGE_BYTES - PNG.length));
    expect(r.ok).toBe(true);
  });

  it("rejects unsupported extensions even with image content", async () => {
    expect((await validateImageFile(file(PNG, "a.gif", "image/png"))).ok).toBe(false);
    expect((await validateImageFile(file(PNG, "a", "image/png"))).ok).toBe(false);
  });

  it("rejects text renamed to .png", async () => {
    const f = new File(["<html>not an image</html>"], "evil.png", { type: "image/png" });
    const r = await validateImageFile(f);
    expect(r).toMatchObject({ ok: false });
  });

  it("rejects an extension that contradicts the content", async () => {
    const r = await validateImageFile(file(PNG, "a.jpg", "image/jpeg"));
    expect(r).toMatchObject({ ok: false });
  });

  it("rejects a declared type that contradicts the content", async () => {
    const r = await validateImageFile(file(PNG, "a.png", "image/jpeg"));
    expect(r).toMatchObject({ ok: false });
  });
});
