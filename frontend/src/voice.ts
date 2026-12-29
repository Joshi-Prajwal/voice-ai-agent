// Thin TypeScript types and helpers for the browser Web Speech API (no extra library).

export interface SpeechRecognitionResultEventLike {
  results: {
    [index: number]: {
      [index: number]: { transcript: string };
    };
    length: number;
  };
}

export interface SpeechRecognitionErrorEventLike {
  error: string;
}

export interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onresult: ((event: SpeechRecognitionResultEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

interface SpeechWindow extends Window {
  SpeechRecognition?: SpeechRecognitionCtor;
  webkitSpeechRecognition?: SpeechRecognitionCtor;
}

export function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as SpeechWindow;
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function recognitionErrorMessage(errorCode: string): string | null {
  switch (errorCode) {
    case "aborted":
      return null;
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone permission was refused. Allow it in your browser, or type instead.";
    case "no-speech":
      return "Nothing was heard. Try speaking again, or type instead.";
    case "network":
      return "No network connection for voice input. You can type instead.";
    case "audio-capture":
      return "No microphone was found. You can type instead.";
    default:
      return "Voice input stopped unexpectedly. You can type instead.";
  }
}

export function stopSpeaking(): void {
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}

export function hasSpeechSynthesis(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}

export function speakText(
  text: string,
  lang: "en-IN" | "hi-IN",
  onNoHindiVoice: () => void,
  onNotSupported: () => void
): void {
  if (!hasSpeechSynthesis()) {
    onNotSupported();
    return;
  }

  const synth = window.speechSynthesis;
  synth.cancel();

  const voices = synth.getVoices();
  if (lang === "hi-IN" && voices.length > 0) {
    const hindiVoice = voices.find((v) =>
      v.lang.toLowerCase().startsWith("hi")
    );
    if (!hindiVoice) {
      onNoHindiVoice();
      return;
    }
  }

  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = lang;

  const preferred =
    voices.find((v) => v.lang.toLowerCase() === lang.toLowerCase()) ??
    voices.find((v) =>
      v.lang.toLowerCase().startsWith(lang.slice(0, 2).toLowerCase())
    );
  if (preferred) {
    utterance.voice = preferred;
  }

  synth.speak(utterance);
}
