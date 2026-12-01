import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import SmartSearch from "@/features/booking/smart-search";
import { requestJson } from "@/services/http/api-client";

vi.mock("@/services/http/api-client", () => ({ requestJson: vi.fn() }));
beforeEach(() => { requestJson.mockReset(); });

function submit(onPick = vi.fn()) {
  render(<SmartSearch onPick={onPick} />);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "dalawang oras bukas" } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
}

test("clarification appends the sport and preserves ordered results, identifiers and centavos", async () => {
  const result = { type: "court", date: "2030-01-02", courtName: "Court 2", courtId: "pickleball-2", slotIds: ["a", "b"], startAt: "2030-01-02T10:00:00+08:00", endAt: "2030-01-02T12:00:00+08:00", hours: 2, total: 80000 };
  requestJson.mockResolvedValueOnce({ status: "needs_info", message: "Which sport?", choices: ["pickleball", "basketball"] })
    .mockResolvedValueOnce({ status: "ok", understood: "Two hours", currency: "PHP", filters: { sport: "pickleball" }, results: [result, { ...result, courtId: "pickleball-1", courtName: "Court 1", slotIds: ["x", "y"] }] });
  const pick = vi.fn();
  submit(pick);
  fireEvent.click(await screen.findByRole("button", { name: "pickleball" }));
  expect(requestJson.mock.lastCall[1].body.text).toBe("dalawang oras bukas pickleball");
  expect(await screen.findByText("We understood: Two hours")).toBeVisible();
  expect(screen.getAllByText(/₱800$/)).toHaveLength(2);
  fireEvent.click(screen.getAllByRole("button", { name: "Reserve court" })[0]);
  expect(pick).toHaveBeenCalledWith("pickleball", result);
});

test.each([
  [422, "Describe the date.", "Describe the date."],
  [429, "", /search is busy/],
  [503, "", /search is unavailable/],
])("HTTP %i keeps manual booking available", async (status, message, expected) => {
  requestJson.mockRejectedValue({ status, message });
  submit();
  expect(await screen.findByRole("alert")).toHaveTextContent(expected);
  expect(screen.getByRole("link")).toHaveAttribute("href", "#manual-booking");
});

test("a valid empty search suggests another day or budget", async () => {
  requestJson.mockResolvedValue({ status: "ok", understood: "Evening", filters: { sport: "basketball" }, currency: "PHP", results: [] });
  submit();
  expect(await screen.findByText(/No matches/)).toBeVisible();
});
