import type { HumanCase, Slot } from "../api.ts";

interface HumanQueueProps {
  cases: HumanCase[];
  freeSlots: Slot[];
  resolvingId: string | null;
  onResolve: (
    threadId: string,
    action: "keep" | "release" | "move",
    slotId: Slot | null
  ) => void;
}

export default function HumanQueue({
  cases,
  freeSlots,
  resolvingId,
  onResolve,
}: HumanQueueProps) {
  return (
    <section
      aria-labelledby="human-queue-heading"
      className="min-w-0 rounded-lg border border-line bg-surface p-3.5 sm:p-4"
    >
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2
          id="human-queue-heading"
          className="text-[20px] font-semibold leading-tight text-ink"
        >
          Needs a person
        </h2>
        <span className="text-[14px] text-muted">Urgent first</span>
      </div>

      {cases.length === 0 ? (
        <p className="rounded-md border border-dashed border-line bg-canvas p-4 text-[14px] text-muted">
          No cases need you right now.
        </p>
      ) : (
        <ul className="flex flex-col gap-3">
          {cases.map((item) => {
            const isUrgent = item.priority === "high";
            const isBusy = resolvingId === item.thread_id;

            return (
              <li
                key={item.thread_id}
                className={`min-w-0 rounded-md border p-3 break-words [overflow-wrap:anywhere] ${
                  isUrgent
                    ? "border-urgent-ink/40 border-l-4 border-l-urgent-ink bg-urgent-bg"
                    : "border-held-ink/30 border-l-4 border-l-held-ink bg-held-bg"
                }`}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded px-2 py-0.5 text-[14px] font-semibold leading-none ${
                      isUrgent
                        ? "bg-urgent-ink text-white"
                        : "bg-held-ink text-white"
                    }`}
                  >
                    {isUrgent ? "Urgent" : "Needs review"}
                  </span>
                  <span className="text-[16px] font-semibold text-ink">
                    {item.customer_name || `Visit ${item.visit_id}`}
                  </span>
                </div>
                <p
                  className={`mt-1.5 max-w-[65ch] text-[15px] ${
                    isUrgent ? "text-urgent-ink" : "text-held-ink"
                  }`}
                >
                  {item.reason}
                </p>

                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => onResolve(item.thread_id, "keep", null)}
                    className="min-h-[44px] rounded-md bg-action px-3.5 text-[14px] font-semibold text-white hover:bg-action-hover disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Keep slot
                  </button>
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => onResolve(item.thread_id, "release", null)}
                    className="min-h-[44px] rounded-md border border-line bg-surface px-3.5 text-[14px] font-semibold text-ink hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Release slot
                  </button>
                  {freeSlots.map((slot) => (
                    <button
                      key={slot}
                      type="button"
                      disabled={isBusy}
                      onClick={() => onResolve(item.thread_id, "move", slot)}
                      className="min-h-[44px] rounded-md border border-line bg-surface px-3.5 text-[14px] font-semibold text-ink hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      Move to {slot}
                    </button>
                  ))}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
