import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import BookingFlow from "@/features/booking/booking-flow";
import { mockAvailability } from "@/mocks/scheduling";
import { getSchedule } from "@/services/booking/scheduling-service";
import { createHold } from "@/services/booking/hold-service";

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(location.search) }));
vi.mock("@/services/booking/scheduling-service", () => ({ getSchedule: vi.fn() }));
vi.mock("@/services/booking/hold-service", () => ({ createHold: vi.fn(), getHold: vi.fn(() => new Promise(() => {})) }));

test("repeat switches and confirmed holds display during revalidation", async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const date = "2030-01-01", now = "2029-12-31T23:00:00Z";
  const component = () => <BookingFlow facility={{ id: "rim-and-rally", sports: ["pickleball", "basketball"] }} serverNow={now} />;
  history.replaceState(null, "", "?sport=pickleball&date=" + date);
  const pending = [];
  getSchedule.mockImplementation(query => new Promise((resolve, reject) => pending.push({ query, resolve, reject })));
  const finish = async request => {
    await new Promise(resolve => setTimeout(resolve, 240));
    await act(() => request.resolve(mockAvailability(request.query, new Date(now))));
  };
  const { rerender } = render(component());
  await waitFor(() => expect(pending.length).toBe(1));
  await finish(pending[0]);
  const switchSport = sport => {
    fireEvent.click(screen.getByRole("button", { name: sport, exact: true }));
    rerender(component());
  };
  switchSport("basketball");
  await finish(pending[1]);
  const start = performance.now();
  switchSport("pickleball");
  const slotId = "slot-" + date + "_pickleball-1_8";
  const cachedMs = screen.queryAllByTestId(slotId).length ? performance.now() - start : null;
  await finish(pending[2]);
  const freshMs = performance.now() - start;
  let acknowledge;
  createHold.mockImplementation(() => new Promise(resolve => {
    acknowledge = () => resolve({ id: "one", context: {...pending[2].query, mode:"court"}, slots: [mockAvailability(pending[2].query).courts[0].slots[0]], quote:{totalAmount:40000}, serverNow:now, expiresAt:"2029-12-31T23:10:00Z", revision:1 });
  }));
  const button = screen.getAllByTestId(slotId)[0];
  fireEvent.click(button);
  fireEvent.click(button);
  expect(createHold).toHaveBeenCalledTimes(1);
  const ack = performance.now();
  await act(acknowledge);
  expect(button).toHaveAttribute("aria-pressed", "true");
  console.log({ visibleMs: Math.round(cachedMs ?? freshMs), freshMs: Math.round(freshMs), selectedMs: Math.round(performance.now()-ack), usable: !button.disabled, requests:pending.length });
  expect(cachedMs).not.toBeNull();
  expect(button).toBeEnabled();
  const count = pending.length;
  fireEvent(window, new Event("online"));
  fireEvent.focus(window);
  expect(pending.length).toBe(count);
  await act(() => pending.at(-1).reject(new Error("Offline")));
  expect(screen.getByText("Try again")).toBeVisible();
  expect(button).toHaveAttribute("aria-pressed", "true");
});


test("rapid sport and date changes reuse the pending view and ignore late replies", async () => {
  sessionStorage.clear();
  history.replaceState(null, "", "?sport=pickleball&date=2030-01-01");
  const pending = [];
  getSchedule.mockImplementation(query => new Promise(resolve => pending.push({ query, resolve })));
  const element = () => <BookingFlow facility={{ id: "rim-and-rally", sports: ["pickleball", "basketball"] }} serverNow="2030-01-01T07:00:00+08:00" />;
  const { rerender } = render(element());
  await waitFor(() => expect(pending).toHaveLength(1));
  for (const name of ["basketball", "Next day", "Previous day"]) {
    fireEvent.click(screen.getByRole("button", { name, exact: true }));
    rerender(element());
  }
  expect(pending).toHaveLength(3);
  for (const index of [1, 0, 2]) {
    const { query, resolve } = pending[index];
    await act(() => resolve(mockAvailability(query)));
  }
  expect(screen.getByLabelText("Choose court")).toHaveValue("basketball-1");
  expect(screen.getAllByTestId("slot-2030-01-01_basketball-1_8")).toHaveLength(2);
});
