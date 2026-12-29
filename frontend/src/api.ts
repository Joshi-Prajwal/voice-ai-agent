export type Slot = "09-11" | "11-13" | "14-16" | "16-18";
export type ScheduleStatus =
  | "booked"
  | "confirmed"
  | "held"
  | "tentative"
  | "released";
export type VisitStatus =
  | "booked"
  | "confirmed"
  | "cancelled"
  | "rescheduled"
  | "needs_human";

export interface Visit {
  id: number;
  customer_id: number;
  customer_name: string;
  phone: string;
  language: "en" | "hi" | "hinglish";
  do_not_call: boolean;
  appliance: string;
  problem: string | null;
  landmark: string | null;
  status: VisitStatus;
  requested_date: string | null;
  source: "booking" | "waiting_list";
}

export interface ScheduleRow {
  visit_id: number;
  technician_id: number;
  technician: string;
  slot_id: Slot;
  customer: string;
  appliance: string;
  status: ScheduleStatus;
  reason: string | null;
}

export interface HumanCase {
  thread_id: string;
  visit_id: number;
  customer_name: string;
  agent: string;
  action: string;
  reason: string;
  sent_to_human: boolean;
  priority: "normal" | "high";
  human_status: "open" | "resolved";
}

export interface Placement {
  customer_id: number;
  customer_name: string;
  visit_id: number;
  slot_id: Slot;
}

export interface StartCallReply {
  thread_id: string;
  message: string;
  expects: "key" | "text" | null;
}

export interface CallInputRequest {
  type: "key" | "text" | "no_answer";
  value: string | null;
}

export interface CallInputReply {
  message: string;
  done: boolean;
  needs_human: boolean;
  expects: "key" | "text" | null;
  outcome: string | null;
  reason: string | null;
}

export interface HumanResolveRequest {
  action: "keep" | "release" | "move";
  slot_id: Slot | null;
}

export interface WaitingCustomer {
  customer_id: number;
  customer_name: string;
  appliance: string;
  preferred_slot: Slot | null;
}

export const SLOTS: Slot[] = ["09-11", "11-13", "14-16", "16-18"];

export const TECHNICIANS: Array<{ id: number; name: string }> = [
  { id: 1, name: "Arun Rao" },
  { id: 2, name: "Neha Singh" },
  { id: 3, name: "Vikram Kumar" },
];

export const SERVER_ERROR_MESSAGE =
  "Could not reach the server. Check that it is running, then try again.";

export const USE_FAKE = import.meta.env.VITE_USE_FAKE === "true";
const API_URL = (
  import.meta.env.VITE_API_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

// ---------- Real HTTP implementation ----------

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
  } catch {
    throw new Error(SERVER_ERROR_MESSAGE);
  }
  if (!response.ok) {
    let detail: string | null = null;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail.trim()) {
        detail = body.detail.trim();
      }
    } catch {
      detail = null;
    }
    throw new Error(detail ?? `Request failed (${response.status}).`);
  }
  return (await response.json()) as T;
}

// ---------- Fake implementation matching app/db/seed.py ----------

interface FakeCallState {
  threadId: string;
  visitId: number;
  menuChoice: "confirm" | "cancel" | "reschedule" | null;
  noAnswerCount: number;
  wrongKeyCount: number;
  vagueCount: number;
  stage: "menu" | "details" | "choose_slot" | "done";
  offeredSlots: Slot[];
  ended: boolean;
}

const MENU_PROMPT =
  "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.";

const DANGER_WORDS = [
  "burning",
  "smoke",
  "spark",
  "shock",
  "gas",
  "jalne ki badbu",
  "dhuan",
  "जलने",
  "धुआं",
];

const DO_NOT_CALL_WORDS = [
  "do not call",
  "don't call",
  "stop calling",
  "call mat",
  "दोबारा कॉल मत",
];

const CHANGED_MIND_WORDS = [
  "not be home",
  "not home",
  "won't be home",
  "nahi rahunga",
  "nahi milunga",
  "ghar par nahi",
  "नहीं रहूंगा",
  "cancel",
];

const REPAIR_COST_WORDS = [
  "repair cost",
  "how much",
  "total cost",
  "kitna kharcha",
  "कितना खर्च",
];

const VAGUE_WORDS = ["after lunch", "maybe", "sometime", "dopahar", "दोपहर"];

function cloneSeed(): {
  visits: Visit[];
  schedule: ScheduleRow[];
  waiting: WaitingCustomer[];
  humanCases: HumanCase[];
  nextVisitId: number;
} {
  const visits: Visit[] = [
    {
      id: 1,
      customer_id: 1,
      customer_name: "Asha Patel",
      phone: "+910000000001",
      language: "hi",
      do_not_call: false,
      appliance: "Refrigerator",
      problem: null,
      landmark: null,
      status: "booked",
      requested_date: null,
      source: "booking",
    },
    {
      id: 2,
      customer_id: 2,
      customer_name: "Kabir Shah",
      phone: "+910000000002",
      language: "en",
      do_not_call: false,
      appliance: "Washing machine",
      problem: null,
      landmark: null,
      status: "booked",
      requested_date: null,
      source: "booking",
    },
    {
      id: 3,
      customer_id: 3,
      customer_name: "Meera Iyer",
      phone: "+910000000003",
      language: "en",
      do_not_call: false,
      appliance: "Microwave",
      problem: null,
      landmark: null,
      status: "booked",
      requested_date: null,
      source: "booking",
    },
    {
      id: 4,
      customer_id: 4,
      customer_name: "Rohan Das",
      phone: "+910000000004",
      language: "hi",
      do_not_call: false,
      appliance: "Air conditioner",
      problem: null,
      landmark: null,
      status: "booked",
      requested_date: null,
      source: "booking",
    },
    {
      id: 5,
      customer_id: 5,
      customer_name: "Diya Joshi",
      phone: "+910000000005",
      language: "hi",
      do_not_call: false,
      appliance: "Water purifier",
      problem: null,
      landmark: null,
      status: "booked",
      requested_date: null,
      source: "booking",
    },
    {
      id: 6,
      customer_id: 6,
      customer_name: "Ishaan Roy",
      phone: "+910000000006",
      language: "en",
      do_not_call: false,
      appliance: "Refrigerator",
      problem: null,
      landmark: null,
      status: "booked",
      requested_date: null,
      source: "booking",
    },
    {
      id: 7,
      customer_id: 7,
      customer_name: "Tara Nair",
      phone: "+910000000007",
      language: "en",
      do_not_call: false,
      appliance: "Washing machine",
      problem: null,
      landmark: null,
      status: "booked",
      requested_date: null,
      source: "booking",
    },
    {
      id: 8,
      customer_id: 8,
      customer_name: "Anaya Jain",
      phone: "+910000000008",
      language: "en",
      do_not_call: false,
      appliance: "Air conditioner",
      problem: null,
      landmark: null,
      status: "booked",
      requested_date: null,
      source: "booking",
    },
    {
      id: 9,
      customer_id: 9,
      customer_name: "Dev Menon",
      phone: "+910000000009",
      language: "hi",
      do_not_call: false,
      appliance: "Microwave",
      problem: null,
      landmark: null,
      status: "booked",
      requested_date: null,
      source: "booking",
    },
    {
      id: 10,
      customer_id: 10,
      customer_name: "Nisha Verma",
      phone: "+910000000010",
      language: "hi",
      do_not_call: false,
      appliance: "Water purifier",
      problem: null,
      landmark: null,
      status: "booked",
      requested_date: null,
      source: "booking",
    },
  ];

  const schedule: ScheduleRow[] = [
    {
      visit_id: 1,
      technician_id: 1,
      technician: "Arun Rao",
      slot_id: "09-11",
      customer: "Asha Patel",
      appliance: "Refrigerator",
      status: "booked",
      reason: null,
    },
    {
      visit_id: 2,
      technician_id: 1,
      technician: "Arun Rao",
      slot_id: "11-13",
      customer: "Kabir Shah",
      appliance: "Washing machine",
      status: "booked",
      reason: null,
    },
    {
      visit_id: 3,
      technician_id: 1,
      technician: "Arun Rao",
      slot_id: "14-16",
      customer: "Meera Iyer",
      appliance: "Microwave",
      status: "booked",
      reason: null,
    },
    {
      visit_id: 4,
      technician_id: 1,
      technician: "Arun Rao",
      slot_id: "16-18",
      customer: "Rohan Das",
      appliance: "Air conditioner",
      status: "booked",
      reason: null,
    },
    {
      visit_id: 5,
      technician_id: 2,
      technician: "Neha Singh",
      slot_id: "09-11",
      customer: "Diya Joshi",
      appliance: "Water purifier",
      status: "booked",
      reason: null,
    },
    {
      visit_id: 6,
      technician_id: 2,
      technician: "Neha Singh",
      slot_id: "11-13",
      customer: "Ishaan Roy",
      appliance: "Refrigerator",
      status: "booked",
      reason: null,
    },
    {
      visit_id: 7,
      technician_id: 2,
      technician: "Neha Singh",
      slot_id: "14-16",
      customer: "Tara Nair",
      appliance: "Washing machine",
      status: "booked",
      reason: null,
    },
    {
      visit_id: 8,
      technician_id: 3,
      technician: "Vikram Kumar",
      slot_id: "09-11",
      customer: "Anaya Jain",
      appliance: "Air conditioner",
      status: "booked",
      reason: null,
    },
    {
      visit_id: 9,
      technician_id: 3,
      technician: "Vikram Kumar",
      slot_id: "11-13",
      customer: "Dev Menon",
      appliance: "Microwave",
      status: "booked",
      reason: null,
    },
    {
      visit_id: 10,
      technician_id: 3,
      technician: "Vikram Kumar",
      slot_id: "16-18",
      customer: "Nisha Verma",
      appliance: "Water purifier",
      status: "booked",
      reason: null,
    },
  ];

  const waiting: WaitingCustomer[] = [
    {
      customer_id: 11,
      customer_name: "Riya Bose",
      appliance: "Refrigerator",
      preferred_slot: "09-11",
    },
    {
      customer_id: 12,
      customer_name: "Amit Sethi",
      appliance: "Washing machine",
      preferred_slot: "11-13",
    },
    {
      customer_id: 13,
      customer_name: "Kavya Bhat",
      appliance: "Air conditioner",
      preferred_slot: "14-16",
    },
    {
      customer_id: 14,
      customer_name: "Omar Khan",
      appliance: "Microwave",
      preferred_slot: "16-18",
    },
  ];

  return { visits, schedule, waiting, humanCases: [], nextVisitId: 11 };
}

let fakeDb = cloneSeed();
const fakeCalls = new Map<string, FakeCallState>();
let callSeq = 1;

function delay(ms = 220): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function findFreeTechnician(slotId: Slot): { id: number; name: string } | null {
  for (const tech of TECHNICIANS) {
    const taken = fakeDb.schedule.some(
      (row) =>
        row.technician_id === tech.id &&
        row.slot_id === slotId &&
        row.status !== "released"
    );
    if (!taken) {
      return tech;
    }
  }
  return null;
}

function getFreeSlots(): Slot[] {
  return SLOTS.filter((slot) => findFreeTechnician(slot) !== null);
}

function includesAny(text: string, words: string[]): boolean {
  const lower = text.toLowerCase();
  return words.some((word) => lower.includes(word));
}

function extractSlot(text: string): Slot | null {
  for (const slot of SLOTS) {
    if (text.includes(slot)) {
      return slot;
    }
  }
  if (/9\s*(se|to|-)\s*11/i.test(text) || /सुबह\s*9/i.test(text)) return "09-11";
  if (/11\s*(se|to|-)\s*13/i.test(text) || /11\s*to\s*1\b/i.test(text)) {
    return "11-13";
  }
  if (/14\s*(se|to|-)\s*16/i.test(text) || /2\s*(se|to|-)\s*4/i.test(text)) {
    return "14-16";
  }
  if (/16\s*(se|to|-)\s*18/i.test(text) || /4\s*(se|to|-)\s*6/i.test(text)) {
    return "16-18";
  }
  return null;
}

function createFakeHumanCase(
  call: FakeCallState,
  visit: Visit,
  priority: "normal" | "high",
  reason: string,
  action: string
): void {
  const row = fakeDb.schedule.find((r) => r.visit_id === visit.id);
  if (row) {
    row.status = "held";
    row.reason = reason;
  }
  visit.status = "needs_human";
  fakeDb.humanCases.push({
    thread_id: call.threadId,
    visit_id: visit.id,
    customer_name: visit.customer_name,
    agent: priority === "high" ? "detail" : "decision",
    action,
    reason,
    sent_to_human: true,
    priority,
    human_status: "open",
  });
}

function sortHumanCases(cases: HumanCase[]): HumanCase[] {
  return [...cases].sort((a, b) => {
    if (a.priority === b.priority) return 0;
    return a.priority === "high" ? -1 : 1;
  });
}

export async function getVisits(): Promise<Visit[]> {
  if (!USE_FAKE) {
    return requestJson<Visit[]>("/visits");
  }
  await delay(120);
  return fakeDb.visits.map((v) => ({ ...v }));
}

export async function getSchedule(): Promise<ScheduleRow[]> {
  if (!USE_FAKE) {
    return requestJson<ScheduleRow[]>("/schedule");
  }
  await delay(120);
  return fakeDb.schedule
    .filter((r) => r.status !== "released")
    .map((r) => ({ ...r }));
}

export async function getHumanCases(): Promise<HumanCase[]> {
  if (!USE_FAKE) {
    return requestJson<HumanCase[]>("/human-cases");
  }
  await delay(120);
  return sortHumanCases(
    fakeDb.humanCases
      .filter((c) => c.human_status === "open")
      .map((c) => ({ ...c }))
  );
}

export async function getWaitingCustomers(): Promise<WaitingCustomer[]> {
  if (!USE_FAKE) {
    return requestJson<WaitingCustomer[]>("/waiting-list");
  }
  return fakeDb.waiting.map((w) => ({ ...w }));
}

export async function startCall(visitId: number): Promise<StartCallReply> {
  if (!USE_FAKE) {
    return requestJson<StartCallReply>("/calls", {
      method: "POST",
      body: JSON.stringify({ visit_id: visitId }),
    });
  }
  await delay(260);
  const visit = fakeDb.visits.find((v) => v.id === visitId);
  if (!visit) {
    throw new Error(SERVER_ERROR_MESSAGE);
  }
  if (visit.do_not_call) {
    return {
      thread_id: `demo-${callSeq++}`,
      message: `${visit.customer_name} is marked Do not call. No call was placed.`,
      expects: null,
    };
  }
  const threadId = `demo-${callSeq++}`;
  fakeCalls.set(threadId, {
    threadId,
    visitId,
    menuChoice: null,
    noAnswerCount: 0,
    wrongKeyCount: 0,
    vagueCount: 0,
    stage: "menu",
    offeredSlots: [],
    ended: false,
  });
  return { thread_id: threadId, message: MENU_PROMPT, expects: "key" };
}

export async function sendCallInput(
  threadId: string,
  input: CallInputRequest
): Promise<CallInputReply> {
  if (!USE_FAKE) {
    return requestJson<CallInputReply>(`/calls/${threadId}/input`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }
  await delay(280);
  const call = fakeCalls.get(threadId);
  if (!call) {
    throw new Error(SERVER_ERROR_MESSAGE);
  }
  const visit = fakeDb.visits.find((v) => v.id === call.visitId);
  const row = fakeDb.schedule.find((r) => r.visit_id === call.visitId);
  if (!visit) {
    throw new Error(SERVER_ERROR_MESSAGE);
  }

  // Menu stage: keypad or no answer
  if (call.stage === "menu") {
    if (input.type === "no_answer") {
      call.noAnswerCount += 1;
      if (call.noAnswerCount < 2) {
        return {
          message: `No answer. Trying again. ${MENU_PROMPT}`,
          done: false,
          needs_human: false,
          expects: "key",
          outcome: null,
          reason: null,
        };
      }
      call.stage = "done";
      call.ended = true;
      const reason =
        "No answer after two tries; slot held, no technician sent.";
      createFakeHumanCase(call, visit, "normal", reason, "hold_slot");
      return {
        message: "No answer again. Our team will follow up with the customer.",
        done: true,
        needs_human: true,
        expects: null,
        outcome: "needs_human",
        reason,
      };
    }

    const key = (input.value ?? "").trim();
    if (key === "1") {
      call.menuChoice = "confirm";
      call.stage = "details";
      return {
        message:
          visit.language === "hi"
            ? "धन्यवाद, कुछ छोटे सवाल। समस्या क्या है, पास का लैंडमार्क क्या है, और कौन-सा समय स्लॉट ठीक रहेगा?"
            : "Thanks, a few quick questions. What is the problem, a nearby landmark, and which time slot works best?",
        done: false,
        needs_human: false,
        expects: "text",
        outcome: null,
        reason: null,
      };
    }
    if (key === "2") {
      call.menuChoice = "cancel";
      call.stage = "done";
      call.ended = true;
      const reason = "Customer cancelled; slot released.";
      visit.status = "cancelled";
      if (row) {
        row.status = "released";
        row.reason = reason;
      }
      return {
        message: "Your visit is cancelled.",
        done: true,
        needs_human: false,
        expects: null,
        outcome: "cancelled",
        reason,
      };
    }
    if (key === "3") {
      call.menuChoice = "reschedule";
      call.stage = "details";
      return {
        message:
          "Sure, let us find another time. Which slot do you want: 09-11, 11-13, 14-16, or 16-18?",
        done: false,
        needs_human: false,
        expects: "text",
        outcome: null,
        reason: null,
      };
    }

    call.wrongKeyCount += 1;
    if (call.wrongKeyCount < 3) {
      return {
        message: `That is not a valid option. ${MENU_PROMPT}`,
        done: false,
        needs_human: false,
        expects: "key",
        outcome: null,
        reason: null,
      };
    }
    call.stage = "done";
    call.ended = true;
    const reason = "Three invalid key presses; slot held for a person.";
    createFakeHumanCase(call, visit, "normal", reason, "hold_slot");
    return {
      message: "Too many invalid options. Our team will contact the customer.",
      done: true,
      needs_human: true,
      expects: null,
      outcome: "needs_human",
      reason,
    };
  }

  // Details / slot selection stage
  const text = (input.value ?? "").trim();

  // 1. Safety check comes first
  if (includesAny(text, DANGER_WORDS)) {
    call.stage = "done";
    call.ended = true;
    const reason = "Burning smell reported; needs an urgent human call.";
    createFakeHumanCase(call, visit, "high", reason, "urgent_handoff");
    return {
      message:
        "Please stop using the appliance right away, and switch it off and unplug it if safe. Our team is calling you urgently.",
      done: true,
      needs_human: true,
      expects: null,
      outcome: "needs_human",
      reason,
    };
  }

  // 2. Do not call again
  if (includesAny(text, DO_NOT_CALL_WORDS)) {
    call.stage = "done";
    call.ended = true;
    visit.do_not_call = true;
    const reason =
      "Customer asked not to be called again; visit kept for a person to review.";
    createFakeHumanCase(call, visit, "normal", reason, "do_not_call_review");
    return {
      message:
        "Sorry to bother you. We will not call this number again. Our team will check the booking before cancelling anything.",
      done: true,
      needs_human: true,
      expects: null,
      outcome: "needs_human",
      reason,
    };
  }

  // 3. Repair cost question (fails RAG second gate)
  if (includesAny(text, REPAIR_COST_WORDS)) {
    call.stage = "done";
    call.ended = true;
    const reason =
      "Repair cost question cannot be answered from the price list; sent to a person.";
    createFakeHumanCase(call, visit, "normal", reason, "question_handoff");
    return {
      message:
        "I do not have that information. I will ask our team to contact you.",
      done: true,
      needs_human: true,
      expects: null,
      outcome: "needs_human",
      reason,
    };
  }

  // 4. Changed mind
  if (includesAny(text, CHANGED_MIND_WORDS)) {
    call.stage = "done";
    call.ended = true;
    const reason = "Customer changed their mind and asked to cancel; slot released.";
    visit.status = "cancelled";
    if (row) {
      row.status = "released";
      row.reason = reason;
    }
    return {
      message:
        "No problem. Your confirmation is removed and tomorrow's slot is released.",
      done: true,
      needs_human: false,
      expects: null,
      outcome: "cancelled",
      reason,
    };
  }

  // 5. Vague slot check
  const requestedSlot = extractSlot(text);
  if (!requestedSlot && includesAny(text, VAGUE_WORDS)) {
    call.vagueCount += 1;
    if (call.vagueCount >= 2) {
      call.stage = "done";
      call.ended = true;
      const reason = "Time still unclear after one follow-up.";
      createFakeHumanCase(call, visit, "normal", reason, "hold_slot");
      return {
        message: "I will ask our team to call and confirm the exact time.",
        done: true,
        needs_human: true,
        expects: null,
        outcome: "needs_human",
        reason,
      };
    }
    return {
      message: "Would you prefer 14-16 or 16-18?",
      done: false,
      needs_human: false,
      expects: "text",
      outcome: null,
      reason: null,
    };
  }

  // 6. Reschedule or slot change request
  if (
    requestedSlot &&
    row &&
    (call.menuChoice === "reschedule" || requestedSlot !== row.slot_id)
  ) {
    const freeTech = findFreeTechnician(requestedSlot);
    if (!freeTech) {
      const freeSlots = getFreeSlots();
      call.offeredSlots = freeSlots;
      call.stage = "choose_slot";
      const offeredText =
        freeSlots.length > 0 ? freeSlots.join(" or ") : "no free slots tomorrow";
      return {
        message: `${requestedSlot} is full; offered ${offeredText}. Keeping ${row.slot_id} until you choose.`,
        done: false,
        needs_human: false,
        expects: "text",
        outcome: null,
        reason: `${requestedSlot} is full; offered ${offeredText}.`,
      };
    }
    call.stage = "done";
    call.ended = true;
    const reason = `Moved to ${requestedSlot} as requested; ${freeTech.name} is free.`;
    row.technician_id = freeTech.id;
    row.technician = freeTech.name;
    row.slot_id = requestedSlot;
    row.status = "confirmed";
    row.reason = reason;
    visit.status = "rescheduled";
    return {
      message: `All set. Your visit is moved to ${requestedSlot} with ${freeTech.name}.`,
      done: true,
      needs_human: false,
      expects: null,
      outcome: "rescheduled",
      reason,
    };
  }

  // 7. Standard confirmation
  call.stage = "done";
  call.ended = true;
  visit.status = "confirmed";
  visit.problem = text || "General service";
  const reason = "Confirmed by customer; original slot kept.";
  if (row) {
    row.status = "confirmed";
    row.reason = reason;
  }
  return {
    message:
      visit.language === "hi"
        ? `धन्यवाद, आपकी कल की विज़िट ${row?.slot_id ?? ""} स्लॉट में कन्फर्म हो गई है।`
        : `Thank you. Your visit is confirmed for ${row?.slot_id ?? "tomorrow"}.`,
    done: true,
    needs_human: false,
    expects: null,
    outcome: "confirmed",
    reason,
  };
}

export async function resolveHumanCase(
  threadId: string,
  payload: HumanResolveRequest
): Promise<{ ok: boolean }> {
  if (!USE_FAKE) {
    return requestJson<{ ok: boolean }>(`/human-cases/${threadId}/resolve`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }
  await delay(200);
  const humanCase = fakeDb.humanCases.find((c) => c.thread_id === threadId);
  if (!humanCase) {
    return { ok: false };
  }
  const visit = fakeDb.visits.find((v) => v.id === humanCase.visit_id);
  const row = fakeDb.schedule.find((r) => r.visit_id === humanCase.visit_id);

  if (payload.action === "keep" && row && visit) {
    row.status = "confirmed";
    row.reason = "Approved by coordinator; original slot kept.";
    visit.status = "confirmed";
  } else if (payload.action === "release" && row && visit) {
    row.status = "released";
    row.reason = "Released by coordinator.";
    visit.status = "cancelled";
  } else if (payload.action === "move" && payload.slot_id && row && visit) {
    const freeTech = findFreeTechnician(payload.slot_id);
    if (!freeTech) {
      return { ok: false };
    }
    row.technician_id = freeTech.id;
    row.technician = freeTech.name;
    row.slot_id = payload.slot_id;
    row.status = "confirmed";
    row.reason = `Moved to ${payload.slot_id} by coordinator; ${freeTech.name} is free.`;
    visit.status = "rescheduled";
  }
  humanCase.human_status = "resolved";
  return { ok: true };
}

export async function closeDay(): Promise<{ placed: Placement[] }> {
  if (!USE_FAKE) {
    return requestJson<{ placed: Placement[] }>("/day/close", {
      method: "POST",
      body: JSON.stringify({}),
    });
  }
  await delay(250);
  const placed: Placement[] = [];

  for (const slot of SLOTS) {
    let freeTech = findFreeTechnician(slot);
    while (freeTech) {
      const waitIndex = fakeDb.waiting.findIndex(
        (w) => w.preferred_slot === slot || w.preferred_slot === null
      );
      if (waitIndex === -1) break;
      const candidate = fakeDb.waiting.splice(waitIndex, 1)[0];
      const visitId = fakeDb.nextVisitId++;
      const reason = `Filled from waiting list: ${candidate.customer_name}, waiting longest for ${slot}.`;

      fakeDb.visits.push({
        id: visitId,
        customer_id: candidate.customer_id,
        customer_name: candidate.customer_name,
        phone: `+9100000000${candidate.customer_id}`,
        language: "en",
        do_not_call: false,
        appliance: candidate.appliance,
        problem: null,
        landmark: null,
        status: "booked",
        requested_date: null,
        source: "waiting_list",
      });
      fakeDb.schedule.push({
        visit_id: visitId,
        technician_id: freeTech.id,
        technician: freeTech.name,
        slot_id: slot,
        customer: candidate.customer_name,
        appliance: candidate.appliance,
        status: "tentative",
        reason,
      });
      placed.push({
        customer_id: candidate.customer_id,
        customer_name: candidate.customer_name,
        visit_id: visitId,
        slot_id: slot,
      });
      freeTech = findFreeTechnician(slot);
    }
  }
  return { placed };
}

export async function resetDemo(): Promise<{ ok: boolean }> {
  if (!USE_FAKE) {
    return requestJson<{ ok: boolean }>("/demo/reset", {
      method: "POST",
    });
  }
  await delay(150);
  fakeDb = cloneSeed();
  fakeCalls.clear();
  callSeq = 1;
  return { ok: true };
}
