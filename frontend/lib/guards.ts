/** Small runtime type guards for data read from the network or storage. */

export type Rec = Record<string, unknown>;

export const isRec = (v: unknown): v is Rec => typeof v === "object" && v !== null && !Array.isArray(v);
export const isStr = (v: unknown): v is string => typeof v === "string";
export const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
export const isBool = (v: unknown): v is boolean => typeof v === "boolean";
export const isNullableNum = (v: unknown): v is number | null => v === null || isNum(v);
export const isNullableStr = (v: unknown): v is string | null => v === null || isStr(v);

export function isArrOf<T>(v: unknown, guard: (x: unknown) => x is T): v is T[] {
  return Array.isArray(v) && v.every(guard);
}

export const isStrArr = (v: unknown): v is string[] => isArrOf(v, isStr);
export const isNumArr = (v: unknown): v is number[] => isArrOf(v, isNum);
export const isPoint = (v: unknown): v is [number, number] =>
  Array.isArray(v) && v.length === 2 && isNum(v[0]) && isNum(v[1]);
export const isRing = (v: unknown): v is [number, number][] => isArrOf(v, isPoint);
