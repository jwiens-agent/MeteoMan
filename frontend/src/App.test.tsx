import { fireEvent, render, screen } from "@testing-library/react";
import App from "./App";
import { STEPS } from "./steps";

describe("App shell", () => {
  it("renders every step of W1 in order and starts on the first", () => {
    render(<App />);
    const items = screen.getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual(
      STEPS.map((s, i) => `${i + 1}. ${s.label}`),
    );
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("MeteoMan");
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Location");
  });

  it("moves between steps with Next, Back and the step list", () => {
    render(<App />);
    expect(screen.getByRole("button", { name: "Back" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Stations");
    fireEvent.click(screen.getByRole("button", { name: /Download/ }));
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Download");
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Progress");
  });
});
