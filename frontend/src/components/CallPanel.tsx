import { useState, useRef, useEffect } from "react";
import type { Visit } from "../api.ts";
import {
  getSpeechRecognitionCtor,
  recognitionErrorMessage,
  speakText,
  stopSpeaking,
} from "../voice.ts";
import type { SpeechRecognitionLike } from "../voice.ts";

export interface TranscriptEntry {
  id: number;
  speaker: "agent" | "customer";
  text: string;
  time: string;
  lang: "en" | "hi";
}

export interface ActiveCall {
  threadId: string;
  visitId: number;
  customerName: string;
  expects: "key" | "text" | null;
  lastInputMode: "key" | "text";
  done: boolean;
  needsHuman: boolean;
  outcome: string | null;
  reason: string | null;
  transcript: TranscriptEntry[];
}

interface CallPanelProps {
  visits: Visit[];
  activeCall: ActiveCall | null;
  startingVisitId: number | null;
  isReplying: boolean;
  useFake: boolean;
  onStartCall: (visit: Visit) => void;
  onSendKey: (key: string) => void;
  onNoAnswer: () => void;
  onSendText: (text: string) => void;
}

const KEYPAD_ROWS: Array<Array<{ key: string; hint?: string }>> = [
  [
    { key: "1", hint: "Confirm" },
    { key: "2", hint: "Cancel" },
    { key: "3", hint: "Reschedule" },
  ],
  [{ key: "4" }, { key: "5" }, { key: "6" }],
  [{ key: "7" }, { key: "8" }, { key: "9" }],
  [{ key: "0" }],
];

function containsDevanagari(text: string): boolean {
  return /[\u0900-\u097F]/.test(text);
}

function statusPill(visit: Visit): {
  label: string;
  className: string;
  blockedReason: string | null;
} {
  if (visit.do_not_call) {
    return {
      label: "Do not call",
      className: "bg-urgent-bg text-urgent-ink border border-urgent-ink/30",
      blockedReason: "Do not call",
    };
  }
  switch (visit.status) {
    case "confirmed":
      return {
        label: "Confirmed",
        className: "bg-confirmed-bg text-confirmed-ink",
        blockedReason: null,
      };
    case "needs_human":
      return {
        label: "Held",
        className: "bg-held-bg text-held-ink",
        blockedReason: "Waiting for a person",
      };
    case "cancelled":
      return {
        label: "Cancelled",
        className: "bg-canvas text-muted",
        blockedReason: "Cancelled",
      };
    case "rescheduled":
      return {
        label: "Rescheduled",
        className: "bg-confirmed-bg text-confirmed-ink",
        blockedReason: null,
      };
    default:
      return {
        label: "Booked",
        className: "bg-canvas text-muted",
        blockedReason: null,
      };
  }
}

export default function CallPanel({
  visits,
  activeCall,
  startingVisitId,
  isReplying,
  useFake,
  onStartCall,
  onSendKey,
  onNoAnswer,
  onSendText,
}: CallPanelProps) {
  const [language, setLanguage] = useState<"en" | "hi">("en");
  const [replyText, setReplyText] = useState("");
  const [isListening, setIsListening] = useState(false);
  const [readAloud, setReadAloud] = useState(false);
  const [voiceMessage, setVoiceMessage] = useState<string | null>(null);
  const [hindiVoiceNotice, setHindiVoiceNotice] = useState(false);
  const [showAllCustomers, setShowAllCustomers] = useState(false);
  const [pendingSwitchVisit, setPendingSwitchVisit] = useState<Visit | null>(
    null
  );

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const warnedNoHindiRef = useRef(false);
  const lastSpokenIdRef = useRef<number>(0);
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);
  const replyInputRef = useRef<HTMLInputElement | null>(null);

  const callActive = activeCall !== null && !activeCall.done;
  const callEnded = activeCall?.done === true;
  const customerListOpen = !callActive || showAllCustomers;
  const activeVisit = activeCall
    ? visits.find((v) => v.id === activeCall.visitId) ?? null
    : null;
  const nextBookedVisit =
    visits.find((v) => v.status === "booked" && !v.do_not_call) ?? null;

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "nearest",
    });
  }, [activeCall?.transcript.length, isReplying]);

  // Auto-select language when a new call starts, collapse list, and stop previous speech/mic.
  useEffect(() => {
    stopSpeaking();
    if (recognitionRef.current) {
      const old = recognitionRef.current;
      recognitionRef.current = null;
      old.abort();
      setIsListening(false);
    }
    setVoiceMessage(null);
    setPendingSwitchVisit(null);
    setShowAllCustomers(false);
    lastSpokenIdRef.current = 0;

    if (!activeCall) return;
    const visit = visits.find((v) => v.id === activeCall.visitId);
    if (visit) {
      setLanguage(visit.language === "hi" ? "hi" : "en");
    }
  }, [activeCall?.threadId]);

  // Read each newly arrived agent message aloud when enabled.
  useEffect(() => {
    if (!activeCall) return;
    const agentMessages = activeCall.transcript.filter(
      (entry) => entry.speaker === "agent"
    );
    const latest = agentMessages[agentMessages.length - 1];
    if (!latest) return;

    if (!readAloud) {
      lastSpokenIdRef.current = latest.id;
      return;
    }
    if (latest.id <= lastSpokenIdRef.current) return;
    lastSpokenIdRef.current = latest.id;

    const msgLang: "hi-IN" | "en-IN" = containsDevanagari(latest.text)
      ? "hi-IN"
      : "en-IN";
    speakText(
      latest.text,
      msgLang,
      () => {
        if (!warnedNoHindiRef.current) {
          warnedNoHindiRef.current = true;
          setHindiVoiceNotice(true);
        }
      },
      () => {
        setVoiceMessage("Read aloud is not supported in this browser.");
      }
    );
  }, [activeCall?.transcript.length, readAloud]);

  // Stop speech/recognition and expand customer list when call ends.
  useEffect(() => {
    if (activeCall?.done) {
      setPendingSwitchVisit(null);
      setShowAllCustomers(false);
      if (recognitionRef.current) {
        const old = recognitionRef.current;
        recognitionRef.current = null;
        old.abort();
        setIsListening(false);
      }
    }
  }, [activeCall?.done]);

  useEffect(() => {
    return () => {
      stopSpeaking();
      const current = recognitionRef.current;
      recognitionRef.current = null;
      current?.abort();
    };
  }, []);

  const busy = startingVisitId !== null || isReplying;
  const showKeypad = callActive && activeCall?.expects === "key";
  const showTextInput = callActive && activeCall?.expects === "text";

  function requestCall(visit: Visit) {
    if (callActive && activeCall && activeCall.visitId !== visit.id) {
      setPendingSwitchVisit(visit);
      return;
    }
    setVoiceMessage(null);
    setPendingSwitchVisit(null);
    onStartCall(visit);
  }

  function confirmSwitchCall() {
    if (!pendingSwitchVisit) return;
    const target = pendingSwitchVisit;
    setPendingSwitchVisit(null);
    setVoiceMessage(null);
    onStartCall(target);
  }

  function handleSubmitText(event: React.FormEvent) {
    event.preventDefault();
    const cleaned = replyText.trim();
    if (!cleaned || busy || callEnded) return;
    onSendText(cleaned);
    setReplyText("");
  }

  function handleReadAloudToggle() {
    setReadAloud((prev) => {
      const next = !prev;
      if (!next) {
        stopSpeaking();
      }
      return next;
    });
  }

  function handleMicClick() {
    if (isListening) {
      const current = recognitionRef.current;
      recognitionRef.current = null;
      current?.stop();
      setIsListening(false);
      return;
    }

    stopSpeaking();
    setVoiceMessage(null);

    const RecognitionCtor = getSpeechRecognitionCtor();
    if (!RecognitionCtor) {
      setVoiceMessage("Voice input works in Chrome. You can type instead.");
      return;
    }

    const recognition = new RecognitionCtor();
    recognition.lang = language === "hi" ? "hi-IN" : "en-IN";
    recognition.interimResults = false;
    recognition.continuous = false;
    recognition.maxAlternatives = 1;

    recognition.onresult = (event) => {
      if (recognitionRef.current !== recognition) return;
      const transcript = event.results[0]?.[0]?.transcript?.trim() ?? "";
      if (!transcript) {
        setVoiceMessage(
          "Nothing was heard. Try speaking again, or type instead."
        );
        return;
      }
      setReplyText((prev) =>
        prev.trim() ? `${prev.trim()} ${transcript}` : transcript
      );
    };

    recognition.onerror = (event) => {
      if (recognitionRef.current !== recognition) return;
      const msg = recognitionErrorMessage(event.error);
      if (msg) {
        setVoiceMessage(msg);
      }
      setIsListening(false);
      recognitionRef.current = null;
    };

    recognition.onend = () => {
      if (recognitionRef.current !== recognition) return;
      setIsListening(false);
      recognitionRef.current = null;
    };

    recognitionRef.current = recognition;
    try {
      recognition.start();
      setIsListening(true);
    } catch {
      recognitionRef.current = null;
      setIsListening(false);
      setVoiceMessage("Voice input could not start. You can type instead.");
    }
  }

  const activePill = activeVisit ? statusPill(activeVisit) : null;

  // Keep phone call transcript, keypad, and reply box fitted inside dvh viewport on tall phones.
  const activeFlexClass = callActive ? "phone-call-fit" : "";

  return (
    <section
      aria-labelledby="call-heading"
      className={`flex min-w-0 flex-col gap-2.5 rounded-lg border border-line bg-surface p-3 sm:p-3.5 ${activeFlexClass}`}
    >
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2">
        <h2
          id="call-heading"
          className="text-[20px] font-semibold leading-tight text-ink"
        >
          Call
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            aria-pressed={readAloud}
            onClick={handleReadAloudToggle}
            className={`min-h-[44px] rounded-md border px-2.5 text-[14px] font-semibold ${
              readAloud
                ? "border-action bg-action text-white"
                : "border-line bg-canvas text-ink hover:bg-line/40"
            }`}
          >
            {readAloud ? "Read aloud: On" : "Read aloud"}
          </button>
          <div
            role="group"
            aria-label="Reply language"
            className="flex items-center gap-2"
          >
            <button
              type="button"
              onClick={() => setLanguage("en")}
              aria-pressed={language === "en"}
              className={`min-h-[44px] rounded-md border px-2.5 text-[14px] font-semibold ${
                language === "en"
                  ? "border-action bg-surface text-ink"
                  : "border-line bg-canvas text-muted hover:text-ink"
              }`}
            >
              English
            </button>
            <button
              type="button"
              lang="hi"
              onClick={() => setLanguage("hi")}
              aria-pressed={language === "hi"}
              className={`min-h-[44px] rounded-md border px-2.5 text-[14px] font-semibold ${
                language === "hi"
                  ? "border-action bg-surface text-ink"
                  : "border-line bg-canvas text-muted hover:text-ink"
              }`}
            >
              हिन्दी
            </button>
          </div>
        </div>
      </div>

      {hindiVoiceNotice && (
        <p role="status" className="shrink-0 max-w-[65ch] text-[14px] text-muted">
          This computer has no Hindi voice. You can continue with text.
        </p>
      )}

      {/* Compact single-line summary while a call is active */}
      {callActive && activeCall && (
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-md border border-action bg-canvas px-2.5 py-1.5">
          <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 break-words [overflow-wrap:anywhere]">
            <span className="text-[16px] font-semibold text-ink">
              {activeCall.customerName}
            </span>
            {activeVisit && (
              <span className="text-[14px] text-muted">
                {activeVisit.appliance}
              </span>
            )}
            {activePill && (
              <span
                className={`inline-block rounded px-2 py-0.5 text-[14px] font-semibold leading-none ${activePill.className}`}
              >
                {activePill.label}
              </span>
            )}
          </div>
          <button
            type="button"
            aria-expanded={showAllCustomers}
            onClick={() => {
              setPendingSwitchVisit(null);
              setShowAllCustomers((prev) => !prev);
            }}
            className="min-h-[44px] shrink-0 rounded-md border border-line bg-surface px-2.5 text-[14px] font-semibold text-ink hover:bg-line/40"
          >
            {showAllCustomers ? "Hide customers" : "Show all customers"}
          </button>
        </div>
      )}

      {/* In-page confirmation before ending an active call to start another */}
      {pendingSwitchVisit && (
        <div
          role="alertdialog"
          aria-labelledby="switch-call-heading"
          className="shrink-0 rounded-md border border-held-ink/40 bg-held-bg p-3 text-[14px] text-held-ink break-words [overflow-wrap:anywhere]"
        >
          <p id="switch-call-heading" className="font-semibold">
            End the current call?
          </p>
          <p className="mt-0.5 max-w-[65ch]">
            Starting a call with {pendingSwitchVisit.customer_name} will leave{" "}
            {activeCall?.customerName}&apos;s call.
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={confirmSwitchCall}
              className="min-h-[44px] rounded-md bg-action px-3 text-[14px] font-semibold text-white hover:bg-action-hover disabled:cursor-not-allowed disabled:opacity-50"
            >
              End and call {pendingSwitchVisit.customer_name}
            </button>
            <button
              type="button"
              onClick={() => setPendingSwitchVisit(null)}
              className="min-h-[44px] rounded-md border border-line bg-surface px-3 text-[14px] font-semibold text-ink hover:bg-canvas"
            >
              Keep current call
            </button>
          </div>
        </div>
      )}

      {/* Customer list (smoothly collapsible in 200ms while a call is active) */}
      <div
        className="collapsible-panel shrink-0"
        data-open={customerListOpen ? "true" : "false"}
        aria-hidden={!customerListOpen}
      >
        <div className="collapsible-panel-inner">
          <h3 className="mb-1.5 text-[14px] font-semibold text-muted">
            Customers for tomorrow
          </h3>
          <ul className="flex max-h-[308px] flex-col gap-2 overflow-y-auto pr-1">
            {visits.map((visit) => {
              const pill = statusPill(visit);
              const isCallingThis = startingVisitId === visit.id;
              const isActive =
                activeCall?.visitId === visit.id && !activeCall.done;
              const callBlocked = pill.blockedReason !== null;
              return (
                <li
                  key={visit.id}
                  className={`flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-md border p-2.5 ${
                    isActive
                      ? "border-action bg-canvas"
                      : "border-line bg-surface"
                  }`}
                >
                  <div className="min-w-0 flex-1 break-words [overflow-wrap:anywhere]">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[16px] font-semibold text-ink">
                        {visit.customer_name}
                      </span>
                      <span
                        className={`inline-block rounded px-2 py-0.5 text-[14px] font-semibold leading-none ${pill.className}`}
                      >
                        {pill.label}
                      </span>
                    </div>
                    <p className="text-[14px] text-muted">
                      {visit.appliance}
                      {callBlocked && pill.blockedReason !== pill.label
                        ? `, ${pill.blockedReason}`
                        : ""}
                    </p>
                  </div>
                  <button
                    type="button"
                    tabIndex={customerListOpen ? 0 : -1}
                    disabled={callBlocked || busy || isActive}
                    onClick={() => requestCall(visit)}
                    className="min-h-[44px] w-full shrink-0 rounded-md bg-action px-3 text-[14px] font-semibold text-white hover:bg-action-hover disabled:cursor-not-allowed disabled:bg-line disabled:text-muted min-[380px]:w-auto"
                  >
                    {isCallingThis
                      ? "Calling..."
                      : isActive
                        ? "In call"
                        : `Call ${visit.customer_name}`}
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      </div>

      {/* Transcript */}
      <div className="flex min-h-0 flex-1 flex-col border-t border-line pt-2">
        <h3 className="mb-1.5 shrink-0 text-[14px] font-semibold text-muted break-words [overflow-wrap:anywhere]">
          {activeCall ? `On call with ${activeCall.customerName}` : "Transcript"}
        </h3>
        <div
          role="log"
          aria-live="polite"
          aria-label="Call transcript"
          className={`flex min-h-[76px] flex-col gap-2 overflow-y-auto rounded-md border border-line bg-canvas p-2.5 ${
            callActive
              ? "max-h-[164px] flex-1 max-sm:min-h-[68px]"
              : "min-h-[120px] max-h-[216px]"
          }`}
        >
          {activeCall === null ? (
            <p className="m-auto text-center text-[14px] text-muted">
              No calls yet. Choose a customer to start.
            </p>
          ) : (
            <>
              {activeCall.transcript.map((entry) => (
                <div
                  key={entry.id}
                  className={`message-fade-in max-w-[min(92%,60ch)] rounded-md px-3 py-1.5 text-[15px] leading-snug break-words [overflow-wrap:anywhere] ${
                    entry.speaker === "agent"
                      ? "self-start border border-line bg-surface text-ink"
                      : "self-end bg-action text-white"
                  }`}
                >
                  <span
                    className={`mb-0.5 block text-[14px] font-semibold ${
                      entry.speaker === "agent" ? "text-muted" : "text-white/90"
                    }`}
                  >
                    {entry.speaker === "agent"
                      ? "Assistant"
                      : activeCall.customerName}
                  </span>
                  <p lang={containsDevanagari(entry.text) ? "hi" : "en"}>
                    {entry.text}
                  </p>
                </div>
              ))}
              {isReplying && (
                <p className="self-start text-[14px] font-semibold text-muted">
                  Agent is replying...
                </p>
              )}
              <div ref={transcriptEndRef} />
            </>
          )}
        </div>

        {/* Call ended summary replaces keypad and reply box */}
        {callEnded && activeCall && (
          <div
            role="status"
            className={`mt-2.5 shrink-0 rounded-md border px-3 py-2.5 text-[14px] break-words [overflow-wrap:anywhere] ${
              activeCall.needsHuman
                ? "border-held-ink/30 bg-held-bg text-held-ink"
                : "border-confirmed-ink/30 bg-confirmed-bg text-confirmed-ink"
            }`}
          >
            <p className="font-semibold">
              Call ended:{" "}
              {activeCall.outcome
                ? activeCall.outcome.replace(/_/g, " ")
                : "finished"}
            </p>
            {activeCall.reason && (
              <p className="mt-0.5 max-w-[65ch]">{activeCall.reason}</p>
            )}
            {nextBookedVisit ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => requestCall(nextBookedVisit)}
                className="mt-2.5 min-h-[44px] w-full rounded-md bg-action px-4 text-[14px] font-semibold text-white hover:bg-action-hover disabled:cursor-not-allowed disabled:opacity-50"
              >
                {startingVisitId === nextBookedVisit.id
                  ? "Calling..."
                  : "Call next customer"}
              </button>
            ) : (
              <p className="mt-2 font-semibold">
                All customers have been handled.
              </p>
            )}
          </div>
        )}
      </div>

      {/* Keypad input (active key step only, 8px gaps between all buttons) */}
      {showKeypad && (
        <div className="flex shrink-0 flex-col gap-2">
          <div className="grid grid-cols-3 gap-2">
            {KEYPAD_ROWS.flat().map((item) => (
              <button
                key={item.key}
                type="button"
                disabled={busy}
                onClick={() => onSendKey(item.key)}
                className={`flex min-h-[44px] flex-col items-center justify-center rounded-md border border-line bg-surface px-1 py-1 text-ink hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-50 ${
                  item.key === "0" ? "col-start-2" : ""
                }`}
              >
                <span className="text-[16px] font-semibold leading-none">
                  {item.key}
                </span>
                {item.hint && (
                  <span className="text-[13px] leading-tight text-muted">
                    {item.hint}
                  </span>
                )}
              </button>
            ))}
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={onNoAnswer}
            className="min-h-[44px] w-full rounded-md border border-line bg-canvas px-4 text-[14px] font-semibold text-ink hover:bg-line/40 disabled:cursor-not-allowed disabled:opacity-50"
          >
            No answer
          </button>
        </div>
      )}

      {/* Text & mic input (active text step only, 16px text to prevent iOS zoom) */}
      {showTextInput && (
        <form onSubmit={handleSubmitText} className="flex shrink-0 flex-col gap-2">
          <label
            htmlFor="customer-reply"
            className="text-[14px] font-semibold text-ink"
          >
            {language === "hi" ? (
              <span lang="hi">ग्राहक का जवाब</span>
            ) : (
              "Customer reply"
            )}
          </label>
          <div className="flex gap-2">
            <input
              ref={replyInputRef}
              id="customer-reply"
              type="text"
              value={replyText}
              disabled={busy}
              onFocus={() => {
                transcriptEndRef.current?.scrollIntoView({ block: "nearest" });
                replyInputRef.current?.scrollIntoView({ block: "nearest" });
              }}
              onChange={(event) => setReplyText(event.target.value)}
              lang={language === "hi" ? "hi" : "en"}
              placeholder={
                language === "hi"
                  ? "समस्या, लैंडमार्क या समय"
                  : "Problem, landmark, or time"
              }
              className="min-h-[44px] min-w-0 flex-1 rounded-md border border-line bg-surface px-3 text-[16px] text-ink placeholder:text-muted disabled:cursor-not-allowed disabled:bg-canvas"
            />
            <button
              type="button"
              onClick={handleMicClick}
              disabled={busy}
              aria-pressed={isListening}
              aria-label={isListening ? "Stop listening" : "Voice input"}
              className={`min-h-[44px] shrink-0 rounded-md border px-3 text-[14px] font-semibold disabled:cursor-not-allowed disabled:opacity-50 ${
                isListening
                  ? "border-urgent-ink bg-urgent-bg text-urgent-ink"
                  : "border-line bg-surface text-ink hover:bg-canvas"
              }`}
            >
              {isListening ? "Listening..." : "Mic"}
            </button>
          </div>
          {voiceMessage && (
            <p role="alert" className="max-w-[65ch] text-[14px] text-held-ink">
              {voiceMessage}
            </p>
          )}
          <button
            type="submit"
            disabled={busy || !replyText.trim()}
            className="min-h-[44px] w-full rounded-md bg-action px-4 text-[16px] font-semibold text-white hover:bg-action-hover disabled:cursor-not-allowed disabled:bg-line disabled:text-muted"
          >
            {isReplying ? "Agent is replying..." : "Send reply"}
          </button>

          {useFake && (
            <div className="pt-0.5">
              <p className="mb-1.5 text-[14px] text-muted">Quick demo replies</p>
              <div className="flex flex-wrap gap-2">
                {[
                  {
                    label: "Hindi confirm",
                    text: "फ्रिज ठंडा नहीं कर रहा, हनुमान मंदिर के पास, सुबह 9 से 11 बजे आइए",
                  },
                  {
                    label: "Burning smell",
                    text: "गीजर से जलने की बदबू आ रही है और धुआं निकल रहा है",
                  },
                  {
                    label: "Ask for 09-11",
                    text: "Please move me to 09-11",
                  },
                  {
                    label: "Choose 14-16",
                    text: "14-16 works for me",
                  },
                  {
                    label: "Do not call",
                    text: "Please do not call me again",
                  },
                ].map((sample) => (
                  <button
                    key={sample.label}
                    type="button"
                    disabled={busy}
                    onClick={() => onSendText(sample.text)}
                    className="min-h-[44px] rounded-md border border-line bg-canvas px-2.5 text-[14px] text-ink hover:bg-line/40 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {sample.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </form>
      )}
    </section>
  );
}
