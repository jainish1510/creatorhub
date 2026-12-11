import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";
import { describe, expect, it, vi } from "vitest";
import { Badge, Button, EmptyState, Modal, Progress, Switch, Tabs } from "@/components/ui";

describe("ui kit", () => {
  it("button fires onClick and is blocked while loading", () => {
    const fn = vi.fn(); const { rerender } = render(<Button onClick={fn}>Go</Button>);
    fireEvent.click(screen.getByText("Go")); expect(fn).toHaveBeenCalledTimes(1);
    rerender(<Button onClick={fn} loading>Go</Button>); fireEvent.click(screen.getByRole("button")); expect(fn).toHaveBeenCalledTimes(1);
  });
  it("tabs switch", () => { const fn = vi.fn(); render(<Tabs value="a" onChange={fn} tabs={[{ id: "a", label: "A" }, { id: "b", label: "B" }]} />); fireEvent.click(screen.getByText("B")); expect(fn).toHaveBeenCalledWith("b"); });
  it("switch toggles", () => { const fn = vi.fn(); render(<Switch checked={false} onChange={fn} label="Low memory" />); fireEvent.click(screen.getByText("Low memory")); expect(fn).toHaveBeenCalledWith(true); });
  it("modal renders only when open and closes on Escape", () => { const fn = vi.fn(); const { rerender } = render(<Modal open={false} onClose={fn} title="T">body</Modal>); expect(screen.queryByText("body")).toBeNull(); rerender(<Modal open onClose={fn} title="T">body</Modal>); expect(screen.getByText("body")).toBeInTheDocument(); fireEvent.keyDown(document, { key: "Escape" }); expect(fn).toHaveBeenCalled(); });
  it("empty state and badge render text", () => { render(<><EmptyState title="Nothing here" body="Add something" /><Badge>new</Badge><Progress value={0.4} /></>); expect(screen.getByText("Nothing here")).toBeInTheDocument(); expect(screen.getByText("new")).toBeInTheDocument(); });
});
