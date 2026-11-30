import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/api", () => ({
  api: { agents: () => Promise.resolve([{ id: "a1", name: "GitHub triage", tools: ["x"] }]) },
}));

import { CommandPalette } from "./command-palette";
import { useState } from "react";

function Host() {
  const [open, setOpen] = useState(false);
  return <CommandPalette open={open} onOpenChange={setOpen} />;
}

describe("CommandPalette", () => {
  it("opens with Ctrl+K, filters agents and navigates with Enter", async () => {
    render(<Host />);
    expect(screen.queryByRole("dialog")).toBeNull();
    await act(async () => {
      fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await screen.findByText("GitHub triage");
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "triage" } });
    fireEvent.keyDown(screen.getByLabelText("Search"), { key: "Enter" });
    expect(push).toHaveBeenCalledWith("/app/agents/a1");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
