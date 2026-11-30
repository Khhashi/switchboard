import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AgentForm } from "./agent-form";
import { initials, tintFor } from "./agent-avatar";
import { EmptyState, ErrorNote } from "./shell";

describe("AgentAvatar helpers", () => {
  it("derives stable initials and colours", () => {
    expect(initials("GitHub triage")).toBe("GT");
    expect(initials("  slack ")).toBe("S");
    expect(tintFor("abc")).toBe(tintFor("abc"));
  });
});

describe("shell states", () => {
  it("error note offers retry", () => {
    const retry = vi.fn();
    render(<ErrorNote message="Boom" onRetry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Boom");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalled();
  });
  it("empty state renders its action", () => {
    render(<EmptyState title="Nothing" action={<button>Create</button>} />);
    expect(screen.getByRole("button", { name: "Create" })).toBeInTheDocument();
  });
});

describe("AgentForm save state", () => {
  it("keeps Save disabled until something changes", () => {
    render(
      <AgentForm
        initial={{ name: "A", description: "", instructions: "", model: "m", tools: [], auto_approve: [], max_steps: 8 }}
        integrations={[]} models={["m"]} saving={false} error={null} onSave={() => {}}
      />,
    );
    const save = screen.getByRole("button", { name: /save changes/i });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "B" } });
    expect(save).toBeEnabled();
  });
});
