"use client";
import { useEffect, useRef, useState } from "react";
import { requestJson } from "@/services/http/api-client";
import { formatDay, formatTime, money, validDate } from "./scheduling";

const sports = ["pickleball", "basketball"];
const button = "min-h-11 rounded-full border border-ink px-5 text-sm disabled:opacity-50";
const text = (value) => typeof value === "string" && value.trim().length > 0;
const time = (value) => text(value) && /(?:Z|[+-]\d\d:\d\d)$/.test(value) && Number.isFinite(Date.parse(value));

function validResult(row) {
  if (!row || !validDate(row.date) || !text(row.courtName) || !time(row.startAt) || !time(row.endAt) || !Number.isSafeInteger(row.total) || row.total < 0) return false;
  if (row.type === "court") return text(row.courtId) && Array.isArray(row.slotIds) && row.slotIds.length > 0 && row.slotIds.every(text) && row.hours === row.slotIds.length;
  return row.type === "open-play" && text(row.sessionId) && text(row.name) && Number.isInteger(row.seatsLeft) && row.seatsLeft > 0;
}

function validReply(data) {
  if (data?.status === "needs_info") return text(data.message) && Array.isArray(data.choices) && data.choices.length > 0 && data.choices.every((choice) => sports.includes(choice));
  return data?.status === "ok" && text(data.understood) && sports.includes(data.filters?.sport) && data.currency === "PHP" && Array.isArray(data.results) && data.results.every(validResult);
}

export default function SmartSearch({ disabled, onPick }) {
  const [query, setQuery] = useState("");
  const [reply, setReply] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const active = useRef(null);
  useEffect(() => () => active.current?.abort(), []);

  async function search(sentence) {
    if (active.current || disabled) return;
    const input = sentence.trim();
    setReply(null);
    if (!input || input.length > 500) {
      setError("Enter 1–500 characters, including your sport.");
      return;
    }
    const controller = new AbortController();
    active.current = controller;
    setLoading(true);
    setError("");
    try {
      const data = await requestJson("/search", { method: "POST", body: { text: input }, signal: controller.signal, timeoutMs: 45000 });
      if (!validReply(data)) throw new Error("Search returned incomplete information.");
      setReply(data);
    } catch (problem) {
      if (controller.signal.aborted) return;
      if (problem.status === 429) setError("Smart search is busy. You can book manually below.");
      else if (problem.status === 422) setError(problem.message);
      else setError("Smart search is unavailable. You can book manually below.");
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  return <section aria-labelledby="smart-search-title" className="mt-6 rounded-xl border border-ink/25 bg-tan/35 p-5">
    <form onSubmit={(event) => { event.preventDefault(); void search(query); }}>
      <label htmlFor="booking-search" id="smart-search-title" className="font-editorial text-xl">Find a court or Open Play session</label>
      <div className="mt-3 flex flex-col gap-2 sm:flex-row">
        <input id="booking-search" type="search" maxLength={500} required readOnly={loading} value={query} onChange={(event) => { setQuery(event.target.value); setReply(null); setError(""); }} aria-describedby="search-privacy" placeholder="Pickleball bukas ng gabi, under ₱1,000" className="min-h-11 min-w-0 flex-1 rounded-lg border border-ink/30 bg-paper px-4" />
        <button className={button} disabled={disabled || loading}>Search</button>
      </div>
      <p id="search-privacy" className="mt-2 text-xs leading-6">Use English, Filipino, or Taglish. Leave out personal details because a third-party language model processes your search.</p>
    </form>
    {loading && <p role="status" className="mt-4 text-sm">Searching availability…</p>}
    {error && <div className="mt-4 text-sm"><p role="alert">{error}</p><a className="inline-flex min-h-11 items-center underline" href="#manual-booking">Continue with manual booking</a></div>}
    {reply?.status === "needs_info" && <div className="mt-4"><p role="status">{reply.message}</p><div className="mt-2 flex gap-2">{reply.choices.map((sport) => <button key={sport} disabled={disabled} className={button} onClick={() => search(`${query.trim()} ${sport}`)}>{sport}</button>)}</div></div>}
    {reply?.status === "ok" && <div className="mt-4">
      <p role="status" className="text-sm">We understood: {reply.understood}</p>
      {reply.results.length === 0 ? <p className="mt-3 text-sm">No matches. Try another day or a different budget.</p> :
        <ul className="mt-3 space-y-2">{reply.results.map((row) => <li key={row.sessionId || row.slotIds.join("/")} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-ink/20 bg-paper p-4">
          <div><p className="font-semibold">{row.type === "court" ? row.courtName : row.name}</p>
            <p className="text-sm">{formatDay(row.date)} · {formatTime(row.startAt)}–{formatTime(row.endAt)} Manila</p>
            <p className="text-sm">{row.type === "court" ? `${row.hours} hr` : `${row.courtName} · ${row.seatsLeft} seats left`} · {money(row.total)}</p></div>
          <button className={button} disabled={disabled} onClick={() => onPick(reply.filters.sport, row)}>{row.type === "court" ? "Reserve court" : "Join session"}</button>
        </li>)}</ul>}
    </div>}
  </section>;
}
