import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { ConfigOut } from "../api/client";

/** The marker text; the server puts the same words into every file it makes in demo mode. */
export const DEMO_MARKER = "SYNTHETIC DEMO DATA, not real weather";

/**
 * Shown on every step when `/api/config` says `fake_sources` (demo mode): the data come from the
 * built-in generator, so the files must not be used as real weather. Nothing is shown while the
 * settings load, when they cannot be loaded, or when the server uses real sources.
 */
export default function DemoBanner({
  loadConfig = api.config,
}: {
  loadConfig?: () => Promise<ConfigOut>;
}) {
  const [demo, setDemo] = useState(false);

  useEffect(() => {
    let live = true;
    loadConfig()
      .then((c) => live && setDemo(c.fake_sources === true))
      .catch(() => undefined); // the steps that need the settings report the error themselves
    return () => {
      live = false;
    };
    // loadConfig is a stable default or a test stub; the settings are read once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!demo) return null;
  return (
    <aside
      aria-label="Demo data"
      style={{
        background: "#fff3cd",
        border: "2px solid #b58900",
        color: "#3d2f00",
        padding: "0.5rem 1rem",
        margin: "0 0 1rem",
        fontWeight: 600,
      }}
    >
      {DEMO_MARKER}. This server runs on built-in demo sources, so every file it
      makes holds generated numbers. Do not use them for design, simulation or
      reporting.
    </aside>
  );
}
