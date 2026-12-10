/** The steps of the web tool (SPEC W1), in order. Later cards fill in each step. */
export const STEPS = [
  { id: "location", label: "Location" },
  { id: "stations", label: "Stations" },
  { id: "product", label: "Product" },
  { id: "options", label: "Date range and options" },
  { id: "run", label: "Run" },
  { id: "progress", label: "Progress" },
  { id: "download", label: "Download" },
] as const;

export type StepId = (typeof STEPS)[number]["id"];
