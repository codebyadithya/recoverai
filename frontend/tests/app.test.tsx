import { render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { vi } from "vitest";
import { routes } from "../src/app/router";

function renderAt(path: string) {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("down")));
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  return render(<RouterProvider router={router} />);
}

describe("application shell", () => {
  it("mounts and shows the dashboard", async () => {
    renderAt("/");
    expect(await screen.findByRole("heading", { level: 1, name: /receivables command center/i })).toBeInTheDocument();
  });

  it.each([
    ["/invoices", "Invoices"],
    ["/calls", "Voice & Calls"],
    ["/analysis", "Resolution Center"],
    ["/receivables", "Receivables"],
    ["/integrations", "Integrations"],
    ["/monitoring", "Overdue Monitoring"],
    ["/msme", "MSME Samadhaan"],
    ["/settings", "Settings"],
    ["/tasks", "Resolution Tasks"],
    ["/activity", "Activity History"],
  ])("renders %s", async (path, title) => {
    renderAt(path);
    expect(await screen.findByRole("heading", { level: 1, name: title })).toBeInTheDocument();
  });

  it("renders a not-found page for unknown routes", async () => {
    renderAt("/nope");
    expect(await screen.findByRole("heading", { name: /page not found/i })).toBeInTheDocument();
  });

  it("marks the active sidebar item and navigates on click", async () => {
    renderAt("/invoices");
    const nav = screen.getByRole("navigation", { name: "Primary" });
    expect(within(nav).getByRole("link", { name: "Invoices" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: "Overview" })).not.toHaveAttribute("aria-current");

    const { default: userEvent } = await import("@testing-library/user-event");
    await userEvent.click(within(nav).getByRole("link", { name: "Tasks" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Resolution Tasks" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Tasks" })).toHaveAttribute("aria-current", "page");
  });

  it("shows disconnected when the backend is unreachable", async () => {
    renderAt("/");
    const indicators = await screen.findAllByText("Disconnected");
    expect(indicators.length).toBeGreaterThan(0);
  });
});
