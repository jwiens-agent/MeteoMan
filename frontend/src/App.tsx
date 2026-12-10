import { useState } from "react";
import type { ConfigOut } from "./api/client";
import DemoBanner from "./components/DemoBanner";
import JobFlow from "./features/job/JobFlow";
import LocationStep, {
  type LocationSelection,
} from "./features/location/LocationStep";
import { STEPS, type StepId } from "./steps";

export default function App({
  loadConfig,
}: { loadConfig?: () => Promise<ConfigOut> } = {}) {
  const [current, setCurrent] = useState<StepId>(STEPS[0].id);
  const [selection, setSelection] = useState<LocationSelection>(null);
  const index = STEPS.findIndex((s) => s.id === current);
  const step = STEPS[index]!;
  const atLocation = step.id === "location" || step.id === "stations";

  // The location step starts blank each time it is opened, so drop the old choice.
  function go(id: StepId) {
    if ((id === "location" || id === "stations") && !atLocation)
      setSelection(null);
    setCurrent(id);
  }

  return (
    <div className="app">
      <header>
        <h1>MeteoMan</h1>
      </header>
      <DemoBanner loadConfig={loadConfig} />
      <nav aria-label="Steps">
        <ol>
          {STEPS.map((s, i) => (
            <li key={s.id} aria-current={s.id === current ? "step" : undefined}>
              <button type="button" onClick={() => go(s.id)}>
                {i + 1}. {s.label}
              </button>
            </li>
          ))}
        </ol>
      </nav>
      <main aria-labelledby="step-title">
        <h2 id="step-title">{step.label}</h2>
        {atLocation && <LocationStep onChange={setSelection} />}
        <JobFlow step={step.id} selection={selection} onNavigate={go} />
        <div>
          <button
            type="button"
            disabled={index === 0}
            onClick={() => go(STEPS[index - 1]!.id)}
          >
            Back
          </button>
          <button
            type="button"
            disabled={index === STEPS.length - 1}
            onClick={() => go(STEPS[index + 1]!.id)}
          >
            Next
          </button>
        </div>
      </main>
    </div>
  );
}
