/** Product colours for the plan drawing. Colour is never the only signal: every product also has a number and a legend entry. */
export const PRODUCT_COLOURS = [
  { fill: "#c9d6f6", stroke: "#2f55c8", name: "blue" },
  { fill: "#f6d9a8", stroke: "#8a5300", name: "amber" },
  { fill: "#bfe3cb", stroke: "#1c7a43", name: "green" },
  { fill: "#dccbef", stroke: "#6b3fa0", name: "violet" },
] as const;

export function productColour(i: number) {
  return PRODUCT_COLOURS[i % PRODUCT_COLOURS.length];
}
