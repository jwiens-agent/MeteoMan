import { useState } from "react";
import LocationStep from "./features/location/LocationStep";
import { STEPS, type StepId } from "./steps";

export default function App() {
  const [current, setCurrent] = useState<StepId>(STEPS[0].id);
  const index = STEPS.findIndex((s) => s.id === current);
  const step = STEPS[index]!;

  return (
    <div className="app">
      <header>
        <h1>MeteoMan</h1>
      </header>
      <nav aria-label="Steps">
        <ol>
          {STEPS.map((s, i) => (
            <li key={s.id} aria-current={s.id === current ? "step" : undefined}>
              <button type="button" onClick={() => setCurrent(s.id)}>
                {i + 1}. {s.label}
              </button>
            </li>
          ))}
        </ol>
      </nav>
      <main aria-labelledby="step-title">
        <h2 id="step-title">{step.label}</h2>
        {step.id === "location" || step.id === "stations" ? (
          <LocationStep />
        ) : (
          <p>This step is not built yet.</p>
        )}
        <div>
          <button type="button" disabled={index === 0} onClick={() => setCurrent(STEPS[index - 1]!.id)}>
            Back
          </button>
          <button
            type="button"
            disabled={index === STEPS.length - 1}
            onClick={() => setCurrent(STEPS[index + 1]!.id)}
          >
            Next
          </button>
        </div>
      </main>
    </div>
  );
}
