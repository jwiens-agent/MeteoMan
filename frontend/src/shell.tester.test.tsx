import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "./App";

const LABELS = [
  "Location",
  "Stations",
  "Product",
  "Date range and options",
  "Run",
  "Progress",
  "Download",
];

describe("tester: app shell", () => {
  it("renders the MeteoMan heading and the seven steps in order", () => {
    render(<App />);
    expect(screen.getByRole("heading", { level: 1, name: "MeteoMan" })).toBeInTheDocument();
    const items = within(screen.getByRole("navigation", { name: "Steps" })).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual(LABELS.map((l, i) => `${i + 1}. ${l}`));
  });

  it("starts on step 1 with Back disabled, ends on step 7 with Next disabled", () => {
    render(<App />);
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Location");
    expect(screen.getByRole("button", { name: "Back" })).toBeDisabled();
    for (let i = 0; i < 6; i++) fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Download");
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Back" })).toBeEnabled();
  });

  it("jumps via the step list and marks the current step", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /5\. Run/ }));
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Run");
    const current = screen.getAllByRole("listitem").filter((li) => li.getAttribute("aria-current") === "step");
    expect(current).toHaveLength(1);
    expect(current[0]).toHaveTextContent("5. Run");
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Date range and options");
  });
});
