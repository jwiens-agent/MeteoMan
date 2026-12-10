import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { config } from "../features/job/fixtures";
import DemoBanner, { DEMO_MARKER } from "./DemoBanner";

// Cleanup 7 (T30 design note 1): demo mode must be visible in the UI.
describe("DemoBanner", () => {
  it("shows the synthetic-data marker when fake_sources is true", async () => {
    render(
      <DemoBanner
        loadConfig={() => Promise.resolve({ ...config, fake_sources: true })}
      />,
    );
    const banner = await screen.findByLabelText("Demo data");
    expect(banner).toHaveTextContent(DEMO_MARKER);
    expect(DEMO_MARKER).toBe("SYNTHETIC DEMO DATA, not real weather");
  });

  it("shows nothing with real sources", async () => {
    const load = vi.fn().mockResolvedValue({ ...config, fake_sources: false });
    render(<DemoBanner loadConfig={load} />);
    await waitFor(() => expect(load).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByLabelText("Demo data")).toBeNull();
  });

  it("shows nothing, and no error, when the settings cannot be loaded", async () => {
    const load = vi.fn().mockRejectedValue(new Error("down"));
    render(<DemoBanner loadConfig={load} />);
    await waitFor(() => expect(load).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByLabelText("Demo data")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("is part of the app shell, on the first step", async () => {
    render(
      <App
        loadConfig={() => Promise.resolve({ ...config, fake_sources: true })}
      />,
    );
    expect(await screen.findByLabelText("Demo data")).toBeInTheDocument();
  });
});
