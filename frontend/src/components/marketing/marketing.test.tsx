import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { act } from "@testing-library/react";
import { vi } from "vitest";

import { ProductDemo } from "./product-demo";

// Each step schedules the next one, so advance time in small slices.
function run(ms: number) {
  for (let t = 0; t < ms; t += 100) {
    act(() => {
      vi.advanceTimersByTime(100);
    });
  }
}

describe("ProductDemo", () => {
  it("runs the script, waits for a person, and honours the decision", () => {
    vi.useFakeTimers();
    const { rerender } = render(<ProductDemo scenarioId="support" />);
    run(20_000);
    // The agent never acts on its own: it stops at the approval step.
    expect(screen.getByText(/Approval needed/)).toBeInTheDocument();
    expect(screen.getByText("Returned to sender")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    run(5_000);
    expect(screen.getByText(/nothing was sent/)).toBeInTheDocument();
    expect(screen.getByText(/No refund sent/)).toBeInTheDocument();

    rerender(<ProductDemo scenarioId="finance" />);
    run(20_000);
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    run(5_000);
    expect(screen.getByText(/Posted to #finance/)).toBeInTheDocument();
    vi.useRealTimers();
  });
});
