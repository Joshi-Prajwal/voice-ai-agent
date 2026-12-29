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
    return { confirmed, needYou: humanCases.length, free, tentative };
  }, [schedule, humanCases.length]);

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

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="sticky top-0 z-40 border-b border-line bg-surface">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
          <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
            <h1 className="text-[28px] font-semibold leading-tight text-ink">
              {formatTomorrowHeading()}
            </h1>
            <p className="flex flex-wrap gap-x-4 gap-y-1 text-[16px] text-muted">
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
              className="min-h-[44px] rounded-md bg-action px-4 text-[14px] font-semibold text-white hover:bg-action-hover disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isClosingDay ? "Filling..." : "Fill free slots"}
            </button>
            <button
              type="button"
              disabled={isResetting || isClosingDay}
              onClick={handleReset}
              className="min-h-[44px] rounded-md border border-line bg-surface px-3.5 text-[14px] font-semibold text-ink hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-50"
            >
              Reset demo
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] px-4 py-4 sm:px-6">
        {errorMessage && (
          <div
            role="alert"
            className="mb-4 rounded-md border border-urgent-ink/30 bg-urgent-bg px-4 py-3 text-[16px] text-urgent-ink"
          >
            {errorMessage}
          </div>
        )}

        {/* Below 900px: stack Call -> Needs a person -> Schedule. At 900px+: Call left, right column keeps Schedule and Needs a person tight. */}
        <div className="grid grid-cols-1 gap-5 min-[900px]:grid-cols-[380px_minmax(0,1fr)] min-[900px]:items-start">
          <div className="order-1 min-[900px]:order-none">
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

          <div className="contents min-[900px]:flex min-[900px]:min-w-0 min-[900px]:flex-col min-[900px]:gap-5">
            <div className="order-3 min-w-0 min-[900px]:order-none">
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

            <div className="order-2 min-w-0 min-[900px]:order-none">
              <HumanQueue
                cases={humanCases}
                freeSlots={freeSlots}
                resolvingId={resolvingId}
                onResolve={handleResolve}
              />
            </div>
          </div>
        </div>
      </main>

      {statusNote && (
        <div
          role="status"
          tabIndex={0}
          onMouseEnter={() => setToastPaused(true)}
          onMouseLeave={() => setToastPaused(false)}
          onFocus={() => setToastPaused(true)}
          onBlur={() => setToastPaused(false)}
          className="fixed bottom-4 left-1/2 z-50 w-[min(92vw,520px)] -translate-x-1/2 rounded-md border border-confirmed-ink/40 bg-confirmed-bg px-4 py-3 text-[15px] font-semibold text-confirmed-ink shadow-md"
        >
          {statusNote}
        </div>
      )}
    </div>
  );
}
