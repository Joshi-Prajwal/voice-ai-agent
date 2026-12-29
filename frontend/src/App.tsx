import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  SLOTS,
  TECHNICIANS,
  USE_FAKE,
  closeDay,
  getHumanCases,
  getSchedule,
  getVisits,
  getWaitingCustomers,
  resetDemo,
  resolveHumanCase,
  sendCallInput,
  startCall,
} from "./api.ts";
import type {
  HumanCase,
  ScheduleRow,
  Slot,
  Visit,
  WaitingCustomer,
} from "./api.ts";
import CallPanel from "./components/CallPanel.tsx";
import type { ActiveCall } from "./components/CallPanel.tsx";
import HumanQueue from "./components/HumanQueue.tsx";
import ScheduleBoard from "./components/ScheduleBoard.tsx";
import { useIsPhone } from "./useIsPhone.ts";

type MobileTab = "call" | "schedule" | "human";

function formatTomorrowHeading(): string {
  const tomorrow = new Date(Date.now() + 24 * 60 * 60 * 1000);
  const formatted = new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "long",
    timeZone: "Asia/Kolkata",
  }).format(tomorrow);
  return `Tomorrow, ${formatted}`;
}

function snapshotSchedule(rows: ScheduleRow[]): Map<string, string> {
  const map = new Map<string, string>();
  for (const row of rows) {
    map.set(
      `${row.technician_id}:${row.slot_id}`,
      `${row.visit_id}|${row.status}|${row.reason ?? ""}`
    );
  }
  return map;
}

export default function App() {
  const isPhone = useIsPhone();
  const [mobileTab, setMobileTab] = useState<MobileTab>("call");
  const [visits, setVisits] = useState<Visit[]>([]);
  const [schedule, setSchedule] = useState<ScheduleRow[]>([]);
  const [humanCases, setHumanCases] = useState<HumanCase[]>([]);
  const [waiting, setWaiting] = useState<WaitingCustomer[]>([]);
  const [activeCall, setActiveCall] = useState<ActiveCall | null>(null);
  const [startingVisitId, setStartingVisitId] = useState<number | null>(null);
  const [isReplying, setIsReplying] = useState(false);
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [isClosingDay, setIsClosingDay] = useState(false);
  const [isResetting, setIsResetting] = useState(false);
  const [isInitialLoad, setIsInitialLoad] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusNote, setStatusNote] = useState<string | null>(null);
  const [toastPaused, setToastPaused] = useState(false);
  const [changedKeys, setChangedKeys] = useState<Set<string>>(new Set());

  const prevSnapshotRef = useRef<Map<string, string> | null>(null);
  const entryIdRef = useRef(1);
  const changeTimerRef = useRef<number | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const loadAll = useCallback(async (highlightDiff = false) => {
    const [nextVisits, nextSchedule, nextCases, nextWaiting] = await Promise.all(
      [getVisits(), getSchedule(), getHumanCases(), getWaitingCustomers()]
    );
    const nextSnap = snapshotSchedule(nextSchedule);
    if (highlightDiff && prevSnapshotRef.current) {
      const changed = new Set<string>();
      for (const [key, val] of nextSnap.entries()) {
        if (prevSnapshotRef.current.get(key) !== val) {
          changed.add(key);
        }
      }
      for (const key of prevSnapshotRef.current.keys()) {
        if (!nextSnap.has(key)) {
          changed.add(key);
        }
      }
      if (changed.size > 0) {
        setChangedKeys(changed);
        if (changeTimerRef.current !== null) {
          window.clearTimeout(changeTimerRef.current);
        }
        changeTimerRef.current = window.setTimeout(() => {
          setChangedKeys(new Set());
        }, 650);
      }
    }
    prevSnapshotRef.current = nextSnap;
    setVisits(nextVisits);
    setSchedule(nextSchedule);
    setHumanCases(nextCases);
    setWaiting(nextWaiting);
  }, []);

  useEffect(() => {
    loadAll(false)
      .catch((err: unknown) => {
        setErrorMessage(
          err instanceof Error
            ? err.message
            : "Could not reach the server. Check that it is running, then try again."
        );
      })
      .finally(() => {
        setIsInitialLoad(false);
      });
    return () => {
      if (changeTimerRef.current !== null) {
        window.clearTimeout(changeTimerRef.current);
      }
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
    };
  }, [loadAll]);

  // Dismiss bottom status toast after 6s, staying visible while hovered or focused.
  useEffect(() => {
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
      toastTimerRef.current = null;
    }
    if (!statusNote || toastPaused) return;
    toastTimerRef.current = window.setTimeout(() => {
      setStatusNote(null);
    }, 6000);
    return () => {
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
        toastTimerRef.current = null;
      }
    };
  }, [statusNote, toastPaused]);

  const freeSlots = useMemo<Slot[]>(() => {
    return SLOTS.filter((slot) => {
      const bookedCount = schedule.filter((row) => row.slot_id === slot).length;
      return bookedCount < TECHNICIANS.length;
    });
  }, [schedule]);

  const summary = useMemo(() => {
    const totalCells = TECHNICIANS.length * SLOTS.length;
    const confirmed = schedule.filter((r) => r.status === "confirmed").length;
    const tentative = schedule.filter((r) => r.status === "tentative").length;
    const free = Math.max(0, totalCells - schedule.length);
    const urgentCount = humanCases.filter((c) => c.priority === "high").length;
    return {
      confirmed,
      needYou: humanCases.length,
      urgentCount,
      free,
      tentative,
    };
  }, [schedule, humanCases]);

  const callActive = activeCall !== null && !activeCall.done;

  async function handleStartCall(visit: Visit) {
    setErrorMessage(null);
    setStatusNote(null);
    setStartingVisitId(visit.id);
    try {
      const reply = await startCall(visit.id);
      setActiveCall({
        threadId: reply.thread_id,
        visitId: visit.id,
        customerName: visit.customer_name,
        expects: reply.expects,
        lastInputMode: reply.expects === "text" ? "text" : "key",
        done: reply.expects === null,
        needsHuman: false,
        outcome: null,
        reason: null,
        transcript: [
          {
            id: entryIdRef.current++,
            speaker: "agent",
            text: reply.message,
            time: new Date().toISOString(),
            lang: "en",
          },
        ],
      });
      setMobileTab("call");
    } catch (err) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Could not reach the server. Check that it is running, then try again."
      );
    } finally {
      setStartingVisitId(null);
    }
  }

  async function submitInput(
    type: "key" | "text" | "no_answer",
    value: string | null,
    displayText: string
  ) {
    if (!activeCall) return;
    setErrorMessage(null);
    setStatusNote(null);
    setIsReplying(true);
    const inputMode: "key" | "text" = type === "text" ? "text" : "key";
    const customerEntryId = entryIdRef.current++;

    setActiveCall((prev) =>
      prev
        ? {
            ...prev,
            lastInputMode: inputMode,
            transcript: [
              ...prev.transcript,
              {
                id: customerEntryId,
                speaker: "customer",
                text: displayText,
                time: new Date().toISOString(),
                lang: "en",
              },
            ],
          }
        : prev
    );

    try {
      const reply = await sendCallInput(activeCall.threadId, { type, value });
      if (reply.done) {
        await loadAll(true);
      }
      setActiveCall((prev) =>
        prev
          ? {
              ...prev,
              expects: reply.expects,
              lastInputMode: reply.expects ?? prev.lastInputMode,
              done: reply.done,
              needsHuman: reply.needs_human,
              outcome: reply.outcome,
              reason: reply.reason,
              transcript: [
                ...prev.transcript,
                {
                  id: entryIdRef.current++,
                  speaker: "agent",
                  text: reply.message,
                  time: new Date().toISOString(),
                  lang: "en",
                },
              ],
            }
          : prev
      );
    } catch (err) {
      setActiveCall((prev) =>
        prev
          ? {
              ...prev,
              transcript: prev.transcript.filter(
                (entry) => entry.id !== customerEntryId
              ),
            }
          : prev
      );
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Could not reach the server. Check that it is running, then try again."
      );
    } finally {
      setIsReplying(false);
    }
  }

  async function handleResolve(
    threadId: string,
    action: "keep" | "release" | "move",
    slotId: Slot | null
  ) {
    setErrorMessage(null);
    setStatusNote(null);
    setResolvingId(threadId);
    try {
      await resolveHumanCase(threadId, { action, slot_id: slotId });
      await loadAll(true);
      if (action === "release") {
        setStatusNote(
          "Slot released. Select Fill free slots to assign a waiting customer."
        );
      } else if (action === "keep") {
        setStatusNote("Slot kept and confirmed.");
      } else if (slotId) {
        setStatusNote(`Visit moved to ${slotId}.`);
      }
    } catch (err) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Could not reach the server. Check that it is running, then try again."
      );
    } finally {
      setResolvingId(null);
    }
  }

  async function handleCloseDay() {
    setErrorMessage(null);
    setStatusNote(null);
    setIsClosingDay(true);
    try {
      const result = await closeDay();
      await loadAll(true);
      if (result.placed.length === 0) {
        setStatusNote("No waiting customers matched the open slots.");
      } else {
        const names = result.placed
          .map((p) => `${p.customer_name} (${p.slot_id})`)
          .join(", ");
        setStatusNote(`Filled from waiting list: ${names}.`);
      }
    } catch (err) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Could not reach the server. Check that it is running, then try again."
      );
    } finally {
      setIsClosingDay(false);
    }
  }

  async function handleReset() {
    setErrorMessage(null);
    setStatusNote(null);
    setIsResetting(true);
    try {
      await resetDemo();
      setActiveCall(null);
      await loadAll(true);
    } catch (err) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Could not reach the server. Check that it is running, then try again."
      );
    } finally {
      setIsResetting(false);
    }
  }

  // Shown at top of Schedule and Needs a person on phones while a call is running.
  const activeCallBanner =
    isPhone && callActive && activeCall && mobileTab !== "call" ? (
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-action bg-surface px-3 py-2">
        <span className="text-[14px] font-semibold text-ink break-words [overflow-wrap:anywhere]">
          Call active: {activeCall.customerName}
        </span>
        <button
          type="button"
          onClick={() => setMobileTab("call")}
          className="min-h-[44px] shrink-0 rounded-md bg-action px-3 text-[14px] font-semibold text-white hover:bg-action-hover"
        >
          Back to call
        </button>
      </div>
    ) : null;

  return (
    <div className="min-h-dvh bg-canvas text-ink">
      <header className="sticky top-0 z-40 border-b border-line bg-surface">
        <div className="mx-auto flex max-w-[1760px] flex-wrap items-center justify-between gap-2 px-3 py-2 sm:px-6 sm:py-2.5">
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-5 gap-y-0.5">
            <h1 className="text-[22px] font-semibold leading-tight text-ink sm:text-[28px]">
              {formatTomorrowHeading()}
            </h1>
            <p className="flex flex-wrap gap-x-3 gap-y-0.5 text-[14px] text-muted sm:gap-x-4 sm:text-[16px]">
              <span>
                <strong className="font-semibold text-confirmed-ink">
                  {summary.confirmed}
                </strong>{" "}
                confirmed
              </span>
              <span>
                <strong
                  className={`font-semibold ${
                    summary.needYou > 0 ? "text-urgent-ink" : "text-ink"
                  }`}
                >
                  {summary.needYou}
                </strong>{" "}
                need you
              </span>
              <span>
                <strong className="font-semibold text-ink">
                  {summary.free}
                </strong>{" "}
                free
              </span>
              {summary.tentative > 0 && (
                <span>
                  <strong className="font-semibold text-tentative-ink">
                    {summary.tentative}
                  </strong>{" "}
                  tentative
                </span>
              )}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {USE_FAKE && (
              <span className="rounded-md border border-line bg-canvas px-2.5 py-1 text-[14px] text-muted">
                Demo data
              </span>
            )}
            <button
              type="button"
              disabled={isClosingDay || isResetting}
              onClick={handleCloseDay}
              className="min-h-[44px] rounded-md bg-action px-3.5 text-[14px] font-semibold text-white hover:bg-action-hover disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isClosingDay ? "Filling..." : "Fill free slots"}
            </button>
            <button
              type="button"
              disabled={isResetting || isClosingDay}
              onClick={handleReset}
              className="min-h-[44px] rounded-md border border-line bg-surface px-3 text-[14px] font-semibold text-ink hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-50"
            >
              Reset demo
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1760px] px-3 pt-3 pb-[calc(84px+env(safe-area-inset-bottom))] sm:px-6 sm:pt-4 sm:pb-6">
        {errorMessage && (
          <div
            role="alert"
            className="mb-3 max-w-[75ch] rounded-md border border-urgent-ink/30 bg-urgent-bg px-4 py-3 text-[16px] text-urgent-ink break-words [overflow-wrap:anywhere]"
          >
            {errorMessage}
          </div>
        )}

        {/*
          Single DOM copy of each section across all screen sizes:
          - Phone (< 640px): one active tab at a time with fixed bottom nav bar.
          - Small tablet (640-759px): stacked full-width (Call -> Needs a person -> Schedule).
          - Tablet (760-1099px): Call + Needs a person side by side, Schedule full width below.
          - Laptop (1100-1599px): Call left (390px), Schedule + Needs a person right.
          - Large (1600px+): max-w 1760px, wider Call (440px) and wider Schedule cards.
        */}
        <div className="grid grid-cols-1 gap-4 min-[640px]:gap-5 min-[760px]:grid-cols-[minmax(360px,1.15fr)_minmax(260px,1fr)] min-[760px]:items-start min-[1100px]:grid-cols-[390px_minmax(0,1fr)] min-[1600px]:grid-cols-[440px_minmax(0,1fr)]">
          <div
            className={`min-w-0 min-[760px]:col-start-1 min-[760px]:row-start-1 ${
              mobileTab === "call" ? "block" : "hidden min-[640px]:block"
            }`}
          >
            <CallPanel
              visits={visits}
              activeCall={activeCall}
              startingVisitId={startingVisitId}
              isReplying={isReplying}
              useFake={USE_FAKE}
              onStartCall={handleStartCall}
              onSendKey={(key) => submitInput("key", key, `Pressed ${key}`)}
              onNoAnswer={() => submitInput("no_answer", null, "No answer")}
              onSendText={(text) => submitInput("text", text, text)}
            />
          </div>

          <div className="contents min-[1100px]:col-start-2 min-[1100px]:row-start-1 min-[1100px]:flex min-[1100px]:min-w-0 min-[1100px]:flex-col min-[1100px]:gap-5">
            <div
              className={`min-w-0 min-[760px]:col-start-2 min-[760px]:row-start-1 min-[1100px]:order-2 ${
                mobileTab === "human" ? "block" : "hidden min-[640px]:block"
              }`}
            >
              {activeCallBanner}
              <HumanQueue
                cases={humanCases}
                freeSlots={freeSlots}
                resolvingId={resolvingId}
                onResolve={handleResolve}
              />
            </div>

            <div
              className={`min-w-0 min-[760px]:col-span-2 min-[760px]:row-start-2 min-[1100px]:order-1 ${
                mobileTab === "schedule" ? "block" : "hidden min-[640px]:block"
              }`}
            >
              {activeCallBanner}
              {isInitialLoad ? (
                <section className="rounded-lg border border-line bg-surface p-6 text-[16px] text-muted">
                  Loading tomorrow&apos;s schedule...
                </section>
              ) : (
                <ScheduleBoard
                  schedule={schedule}
                  humanCases={humanCases}
                  waiting={waiting}
                  changedKeys={changedKeys}
                />
              )}
            </div>
          </div>
        </div>
      </main>

      {/* Fixed bottom navigation bar on phones (< 640px) with safe-area padding */}
      {isPhone && (
        <nav
          aria-label="Sections"
          className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface px-2 pt-2 pb-[calc(8px+env(safe-area-inset-bottom))]"
        >
          <div className="grid grid-cols-3 gap-2">
            <button
              type="button"
              aria-current={mobileTab === "call" ? "page" : undefined}
              onClick={() => setMobileTab("call")}
              className={`flex min-h-[44px] items-center justify-center gap-1 rounded-md border px-2 text-[14px] font-semibold leading-tight ${
                mobileTab === "call"
                  ? "border-action bg-action text-white"
                  : "border-line bg-canvas text-ink"
              }`}
            >
              <span>Call</span>
              {callActive && (
                <span className="sr-only">(call active)</span>
              )}
            </button>
            <button
              type="button"
              aria-current={mobileTab === "schedule" ? "page" : undefined}
              onClick={() => setMobileTab("schedule")}
              className={`flex min-h-[44px] items-center justify-center rounded-md border px-2 text-[14px] font-semibold leading-tight ${
                mobileTab === "schedule"
                  ? "border-action bg-action text-white"
                  : "border-line bg-canvas text-ink"
              }`}
            >
              Schedule
            </button>
            <button
              type="button"
              aria-current={mobileTab === "human" ? "page" : undefined}
              onClick={() => setMobileTab("human")}
              className={`flex min-h-[44px] flex-col items-center justify-center gap-1 rounded-md border px-1.5 py-1 text-[14px] font-semibold leading-none min-[420px]:flex-row min-[420px]:gap-1.5 ${
                mobileTab === "human"
                  ? "border-action bg-action text-white"
                  : "border-line bg-canvas text-ink"
              }`}
            >
              <span className="text-center">Needs a person</span>
              <span className="inline-flex items-center gap-1">
                <span
                  className={`inline-flex min-w-[20px] items-center justify-center rounded-full px-1 py-0.5 text-[13px] font-semibold leading-none ${
                    mobileTab === "human"
                      ? "bg-surface text-ink"
                      : "bg-line text-ink"
                  }`}
                >
                  {summary.needYou}
                </span>
                {summary.urgentCount > 0 && (
                  <span className="inline-flex min-w-[20px] items-center justify-center rounded-full bg-urgent-ink px-1 py-0.5 text-[13px] font-semibold leading-none text-white">
                    {summary.urgentCount}
                  </span>
                )}
              </span>
              <span className="sr-only">
                {`${summary.needYou} open ${summary.needYou === 1 ? "case" : "cases"}`}
                {summary.urgentCount > 0 ? `, ${summary.urgentCount} urgent` : ""}
              </span>
            </button>
          </div>
        </nav>
      )}

      {statusNote && (
        <div
          role="status"
          tabIndex={0}
          onMouseEnter={() => setToastPaused(true)}
          onMouseLeave={() => setToastPaused(false)}
          onFocus={() => setToastPaused(true)}
          onBlur={() => setToastPaused(false)}
          className="fixed bottom-[calc(80px+env(safe-area-inset-bottom))] left-1/2 z-50 w-[min(92vw,520px)] -translate-x-1/2 rounded-md border border-confirmed-ink/40 bg-confirmed-bg px-4 py-3 text-[15px] font-semibold text-confirmed-ink shadow-md min-[640px]:bottom-4 break-words [overflow-wrap:anywhere]"
        >
          {statusNote}
        </div>
      )}
    </div>
  );
}
