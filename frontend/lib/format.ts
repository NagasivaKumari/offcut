/** Display formatting. Data is always millimetres; conversion happens only here. */

const num = (n: number, digits = 1) =>
  n.toLocaleString(undefined, { maximumFractionDigits: digits });

export const mm = (n: number) => `${num(n)} mm`;

export function dims(length: number, width: number, thickness?: number | null): string {
  const t = thickness === undefined ? "" : ` × ${thickness === null ? "?" : num(thickness)}`;
  return `${num(length)} × ${num(width)}${t} mm`;
}

export function area(mm2: number): string {
  return mm2 >= 1_000_000 ? `${num(mm2 / 1_000_000, 2)} m²` : `${num(mm2 / 100, 0)} cm²`;
}

export const percent = (fraction: number) => `${num(fraction * 100, 0)} %`;

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function relative(iso: string): string {
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  if (diff < 7 * 86400) return `${Math.floor(diff / 86400)} d ago`;
  return new Date(iso).toLocaleDateString();
}

export const plural = (n: number, word: string, many = `${word}s`) => `${n} ${n === 1 ? word : many}`;
