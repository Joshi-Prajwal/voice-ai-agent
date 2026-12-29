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

function statusPill(visit: Visit): { label: string; className: string } {
  if (visit.do_not_call) {
    return {
      label: "Do not call",
      className: "bg-urgent-bg text-urgent-ink border border-urgent-ink/30",
    };
  }
  switch (visit.status) {
    case "confirmed":
      return {
        label: "Confirmed",
        className: "bg-confirmed-bg text-confirmed-ink",
      };
    case "needs_human":
      return { label: "Held", className: "bg-held-bg text-held-ink" };
    case "cancelled":
      return { label: "Cancelled", className: "bg-canvas text-muted" };
    case "rescheduled":
      return {
        label: "Rescheduled",
        className: "bg-confirmed-bg text-confirmed-ink",
      };
    default:
      return { label: "Booked", className: "bg-canvas text-muted" };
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

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const warnedNoHindiRef = useRef(false);
  const lastSpokenIdRef = useRef<number>(0);
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [activeCall?.transcript.length, isReplying]);

  // Auto-select language when a new call starts, stop previous speech and mic.
  useEffect(() => {
    stopSpeaking();
    if (recognitionRef.current) {
      recognitionRef.current.abort();
      recognitionRef.current = null;
      setIsListening(false);
    }
    setVoiceMessage(null);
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

  // Stop speech/recognition when call ends or component unmounts.
  useEffect(() => {
    if (activeCall?.done && recognitionRef.current) {
      recognitionRef.current.abort();
      recognitionRef.current = null;
      setIsListening(false);
    }
  }, [activeCall?.done]);

  useEffect(() => {
    return () => {
      stopSpeaking();
      recognitionRef.current?.abort();
    };
  }, []);

  const busy = startingVisitId !== null || isReplying;
  const callEnded = activeCall?.done === true;
  const showKeypad =
    activeCall !== null &&
    (activeCall.expects === "key" ||
      (callEnded && activeCall.lastInputMode === "key"));
  const showTextInput =
    activeCall !== null &&
    (activeCall.expects === "text" ||
      (callEnded && activeCall.lastInputMode === "text"));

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
      recognitionRef.current?.stop();
      recognitionRef.current = null;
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
      const transcript = event.results[0]?.[0]?.transcript?.trim() ?? "";
      if (!transcript) {
        setVoiceMessage("Nothing was heard. Try speaking again, or type instead.");
        return;
      }
      setReplyText((prev) => (prev.trim() ? `${prev.trim()} ${transcript}` : transcript));
    };

    recognition.onerror = (event) => {
      const msg = recognitionErrorMessage(event.error);
      if (msg) {
        setVoiceMessage(msg);
      }
      setIsListening(false);
      recognitionRef.current = null;
    };

    recognition.onend = () => {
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

  return (
    <section
      aria-labelledby="call-heading"
      className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="call-heading" className="text-[20px] font-semibold leading-tight text-ink">
          Call
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            aria-pressed={readAloud}
            onClick={handleReadAloudToggle}
            className={`min-h-[44px] rounded-md border px-3 text-[14px] font-semibold transition-colors ${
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
            className="flex rounded-md border border-line bg-canvas p-0.5"
          >
            <button
              type="button"
              onClick={() => setLanguage("en")}
              aria-pressed={language === "en"}
              className={`min-h-[44px] rounded px-3 text-[14px] font-semibold transition-colors ${
                language === "en"
                  ? "bg-surface text-ink shadow-xs"
                  : "text-muted hover:text-ink"
              }`}
            >
              English
            </button>
            <button
              type="button"
              lang="hi"
              onClick={() => setLanguage("hi")}
              aria-pressed={language === "hi"}
              className={`min-h-[44px] rounded px-3 text-[14px] font-semibold transition-colors ${
                language === "hi"
                  ? "bg-surface text-ink shadow-xs"
                  : "text-muted hover:text-ink"
              }`}
            >
              हिन्दी
            </button>
          </div>
        </div>
      </div>

      {hindiVoiceNotice && (
        <p role="status" className="text-[14px] text-muted">
          This computer has no Hindi voice. You can continue with text.
        </p>
      )}

      {/* Customer list */}
      <div>
        <h3 className="mb-2 text-[14px] font-semibold text-muted">
          Customers for tomorrow
        </h3>
        <ul className="flex max-h-[308px] flex-col gap-2 overflow-y-auto pr-1">
          {visits.map((visit) => {
            const pill = statusPill(visit);
            const isCallingThis = startingVisitId === visit.id;
            const isActive = activeCall?.visitId === visit.id && !activeCall.done;
            return (
              <li
                key={visit.id}
                className={`flex items-center justify-between gap-2 rounded-md border p-2.5 ${
                  isActive
                    ? "border-action bg-canvas"
                    : "border-line bg-surface"
                }`}
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate text-[16px] font-semibold text-ink">
                      {visit.customer_name}
                    </span>
                    <span
                      className={`inline-block rounded px-2 py-0.5 text-[14px] font-semibold leading-none ${pill.className}`}
                    >
                      {pill.label}
                    </span>
                  </div>
                  <p className="text-[14px] text-muted">{visit.appliance}</p>
                </div>
                <button
                  type="button"
                  disabled={visit.do_not_call || busy}
                  onClick={() => {
                    setVoiceMessage(null);
                    onStartCall(visit);
                  }}
                  className="min-h-[44px] shrink-0 rounded-md bg-action px-3 text-[14px] font-semibold text-white transition-colors hover:bg-action-hover disabled:cursor-not-allowed disabled:bg-line disabled:text-muted"
                >
                  {isCallingThis ? "Calling..." : `Call ${visit.customer_name}`}
                </button>
              </li>
            );
          })}
        </ul>
      </div>

      {/* Transcript */}
      <div className="border-t border-line pt-3">
        <h3 className="mb-2 text-[14px] font-semibold text-muted">
          {activeCall ? `On call with ${activeCall.customerName}` : "Transcript"}
        </h3>
        <div
          role="log"
          aria-live="polite"
          aria-label="Call transcript"
          className="flex min-h-[140px] max-h-[240px] flex-col gap-2 overflow-y-auto rounded-md border border-line bg-canvas p-3"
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
                  className={`max-w-[92%] rounded-md px-3 py-2 text-[15px] ${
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
                    {entry.speaker === "agent" ? "Assistant" : activeCall.customerName}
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

        {callEnded && activeCall && (
          <div
            role="status"
            className={`mt-3 rounded-md border px-3 py-2.5 text-[14px] ${
              activeCall.needsHuman
                ? "border-held-ink/30 bg-held-bg text-held-ink"
                : "border-confirmed-ink/30 bg-confirmed-bg text-confirmed-ink"
            }`}
          >
            <p className="font-semibold">
              Call ended: {activeCall.outcome ? activeCall.outcome.replace(/_/g, " ") : "finished"}
            </p>
            {activeCall.reason && <p className="mt-0.5">{activeCall.reason}</p>}
          </div>
        )}
      </div>

      {/* Keypad input */}
      {showKeypad && (
        <div className="flex flex-col gap-2">
          <div className="grid grid-cols-3 gap-2">
            {KEYPAD_ROWS.flat().map((item) => (
              <button
                key={item.key}
                type="button"
                disabled={busy || callEnded}
                onClick={() => onSendKey(item.key)}
                className={`flex min-h-[44px] flex-col items-center justify-center rounded-md border border-line bg-surface px-2 py-1.5 text-ink hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-50 ${
                  item.key === "0" ? "col-start-2" : ""
                }`}
              >
                <span className="text-[16px] font-semibold leading-none">
                  {item.key}
                </span>
                {item.hint && (
                  <span className="text-[14px] leading-tight text-muted">
                    {item.hint}
                  </span>
                )}
              </button>
            ))}
          </div>
          <button
            type="button"
            disabled={busy || callEnded}
            onClick={onNoAnswer}
            className="min-h-[44px] w-full rounded-md border border-line bg-canvas px-4 text-[14px] font-semibold text-ink hover:bg-line/40 disabled:cursor-not-allowed disabled:opacity-50"
          >
            No answer
          </button>
        </div>
      )}

      {/* Text & mic input */}
      {showTextInput && (
        <form onSubmit={handleSubmitText} className="flex flex-col gap-2">
          <label htmlFor="customer-reply" className="text-[14px] font-semibold text-ink">
            {language === "hi" ? (
              <span lang="hi">ग्राहक का जवाब</span>
            ) : (
              "Customer reply"
            )}
          </label>
          <div className="flex gap-2">
            <input
              id="customer-reply"
              type="text"
              value={replyText}
              disabled={busy || callEnded}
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
              disabled={busy || callEnded}
              aria-pressed={isListening}
              aria-label={isListening ? "Stop listening" : "Voice input"}
              className={`min-h-[44px] shrink-0 rounded-md border px-3 text-[14px] font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                isListening
                  ? "border-urgent-ink bg-urgent-bg text-urgent-ink"
                  : "border-line bg-surface text-ink hover:bg-canvas"
              }`}
            >
              {isListening ? "Listening..." : "Mic"}
            </button>
          </div>
          {voiceMessage && (
            <p role="alert" className="text-[14px] text-held-ink">
              {voiceMessage}
            </p>
          )}
          <button
            type="submit"
            disabled={busy || callEnded || !replyText.trim()}
            className="min-h-[44px] w-full rounded-md bg-action px-4 text-[16px] font-semibold text-white transition-colors hover:bg-action-hover disabled:cursor-not-allowed disabled:bg-line disabled:text-muted"
          >
            {isReplying ? "Agent is replying..." : "Send reply"}
          </button>

          {useFake && !callEnded && (
            <div className="pt-1">
              <p className="mb-1.5 text-[14px] text-muted">Quick demo replies</p>
              <div className="flex flex-wrap gap-1.5">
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
