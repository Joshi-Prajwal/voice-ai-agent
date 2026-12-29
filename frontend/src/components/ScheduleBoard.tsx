import { SLOTS, TECHNICIANS } from "../api.ts";
import type {
  HumanCase,
  ScheduleRow,
  Slot,
  WaitingCustomer,
} from "../api.ts";

interface ScheduleBoardProps {
  schedule: ScheduleRow[];
  humanCases: HumanCase[];
  waiting: WaitingCustomer[];
  changedKeys: Set<string>;
}

function slotKey(technicianId: number, slotId: Slot): string {
  return `${technicianId}:${slotId}`;
}

function cellAppearance(
  row: ScheduleRow | undefined,
  isUrgent: boolean
): { label: string; className: string } {
  if (!row) {
    return {
      label: "Free",
      className: "border border-dashed border-muted/50 bg-surface text-muted",
    };
  }
  if (isUrgent) {
    return {
      label: "Urgent",
      className: "border border-urgent-ink/40 bg-urgent-bg text-urgent-ink",
    };
  }
  switch (row.status) {
    case "confirmed":
      return {
        label: "Confirmed",
        className:
          "border border-confirmed-ink/30 bg-confirmed-bg text-confirmed-ink",
      };
    case "held":
      return {
        label: "Held",
        className: "border border-held-ink/30 bg-held-bg text-held-ink",
      };
    case "tentative":
      return {
        label: "Tentative",
        className:
          "border border-dashed border-tentative-ink/60 bg-tentative-bg text-tentative-ink",
      };
    default:
      return {
        label: "Booked",
        className: "border border-line bg-canvas text-ink",
      };
  }
}

export default function ScheduleBoard({
  schedule,
  humanCases,
  waiting,
  changedKeys,
}: ScheduleBoardProps) {
  const byCell = new Map<string, ScheduleRow>();
  for (const row of schedule) {
    byCell.set(slotKey(row.technician_id, row.slot_id), row);
  }

  const urgentVisits = new Set(
    humanCases
      .filter((c) => c.human_status === "open" && c.priority === "high")
      .map((c) => c.visit_id)
  );

  return (
    <section
      aria-labelledby="schedule-heading"
      className="rounded-lg border border-line bg-surface p-4"
    >
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="schedule-heading" className="text-[20px] font-semibold leading-tight text-ink">
          Schedule
        </h2>
        <p className="text-[14px] text-muted">
          3 technicians across 4 daily slots
        </p>
      </div>

      {/* Fixed table layout keeps all 4 slot columns equal even as reasons appear. */}
      <div className="overflow-x-auto pb-1">
        <table className="w-full min-w-[780px] table-fixed border-separate border-spacing-2">
          <colgroup>
            <col style={{ width: "136px" }} />
            {SLOTS.map((slot) => (
              <col key={slot} />
            ))}
          </colgroup>
          <thead>
            <tr>
              <th
                scope="col"
                className="px-2 py-1 text-left text-[14px] font-semibold text-muted"
              >
                Technician
              </th>
              {SLOTS.map((slot) => (
                <th
                  key={slot}
                  scope="col"
                  className="px-2 py-1 text-left text-[14px] font-semibold text-muted"
                >
                  {slot}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {TECHNICIANS.map((tech) => (
              <tr key={tech.id}>
                <th
                  scope="row"
                  className="break-words px-2 py-3 text-left align-top text-[16px] font-semibold text-ink"
                >
                  {tech.name}
                </th>
                {SLOTS.map((slot) => {
                  const key = slotKey(tech.id, slot);
                  const row = byCell.get(key);
                  const isUrgent = row ? urgentVisits.has(row.visit_id) : false;
                  const style = cellAppearance(row, isUrgent);
                  const didChange = changedKeys.has(key);

                  return (
                    <td key={slot} className="h-px align-stretch p-0">
                      <div
                        className={`flex h-full min-h-[112px] flex-col break-words rounded-md p-3 ${style.className} ${
                          didChange ? "slot-changed" : ""
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[14px] font-semibold leading-tight">
                            {style.label}
                          </span>
                        </div>
                        {row ? (
                          <>
                            <p className="mt-1 text-[16px] font-semibold leading-snug text-ink">
                              {row.customer}
                            </p>
                            <p className="text-[14px] leading-snug text-muted">
                              {row.appliance}
                            </p>
                            {row.reason && (
                              <p className="mt-2 text-[14px] leading-snug">
                                {row.reason}
                              </p>
                            )}
                          </>
                        ) : (
                          <p className="mt-2 text-[14px] text-muted">
                            No visit assigned
                          </p>
                        )}
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {waiting.length > 0 && (
        <div className="mt-4 border-t border-line pt-3">
          <h3 className="mb-2 text-[14px] font-semibold text-muted">
            Waiting list ({waiting.length})
          </h3>
          <ul className="flex flex-wrap gap-2">
            {waiting.map((person) => (
              <li
                key={person.customer_id}
                className="rounded-md border border-dashed border-tentative-ink/50 bg-tentative-bg px-3 py-1.5 text-[14px] text-tentative-ink"
              >
                <span className="font-semibold">{person.customer_name}</span>:{" "}
                {person.appliance}, prefers {person.preferred_slot ?? "any time"}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
