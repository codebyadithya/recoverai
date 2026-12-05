import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { StatusBadge } from "../src/components/ui/StatusBadge";
import { LoadingState } from "../src/components/ui/LoadingState";
import { ErrorState } from "../src/components/ui/ErrorState";

describe("StatusBadge", () => {
  it("renders a readable label for a known status", () => {
    render(<StatusBadge kind="blocker" status="MISSING_GRN" />);
    expect(screen.getByText("Missing Goods Receipt Note")).toBeInTheDocument();
  });

  it("covers agreed statuses without falling back", () => {
    render(
      <>
        <StatusBadge kind="payment" status="PARTIALLY_PAID" />
        <StatusBadge kind="workflow" status="AWAITING_CUSTOMER" />
        <StatusBadge kind="task" status="AWAITING_APPROVAL" />
        <StatusBadge kind="priority" status="URGENT" />
      </>,
    );
    for (const t of ["Partially Paid", "Awaiting Customer", "Awaiting Approval", "Urgent"]) {
      expect(screen.getByText(t)).toBeInTheDocument();
    }
  });

  it("falls back to a neutral label and preserves the original value", () => {
    render(<StatusBadge kind="payment" status="SOMETHING_NEW" />);
    const el = screen.getByText("Something New");
    expect(el.closest("span[title]")).toHaveAttribute("title", expect.stringContaining("SOMETHING_NEW"));
  });
});

describe("LoadingState", () => {
  it("exposes an accessible status with the label", () => {
    render(<LoadingState label="Loading invoices…" />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading invoices…");
  });
  it("supports skeleton mode", () => {
    render(<LoadingState variant="skeleton" label="Loading table" />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading table");
  });
});

describe("ErrorState", () => {
  it("calls onRetry when the retry button is clicked", async () => {
    const onRetry = vi.fn();
    render(<ErrorState message="Backend down" onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Backend down");
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
  it("omits the retry button when no handler is given", () => {
    render(<ErrorState message="x" />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});
