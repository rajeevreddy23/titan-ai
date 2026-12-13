"use client";

import { useActionState, useEffect, useRef, useState } from "react";
import { Mic, MicOff, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FormMessage, Select } from "@/components/ui/field";
import type { ActionResult } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { Project } from "@/lib/titan";
import { createObjective } from "../workforce-actions";

type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start(): void;
  stop(): void;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onend: (() => void) | null;
  onerror: ((event: { error: string }) => void) | null;
};

function speechRecognition(): (new () => Recognition) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as Record<string, unknown>;
  return (w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null) as (new () => Recognition) | null;
}

const EXAMPLES = [
  "Research our top 3 competitors and write a comparison report",
  "Analyze last quarter's sales data and summarize the trends",
  "Draft a launch plan and announcement post for our new feature",
];

export function Composer({ slug, projects, canRun }: { slug: string; projects: Project[]; canRun: boolean }) {
  const [state, action, pending] = useActionState<ActionResult | null, FormData>(createObjective.bind(null, slug), null);
  const [text, setText] = useState("");
  const [listening, setListening] = useState(false);
  const [via, setVia] = useState<"text" | "voice">("text");
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [supported, setSupported] = useState(false);
  const recognition = useRef<Recognition | null>(null);

  useEffect(() => {
    // Feature detection must run after hydration.
    const id = requestAnimationFrame(() => setSupported(speechRecognition() !== null));
    return () => cancelAnimationFrame(id);
  }, []);

  function toggleVoice() {
    if (listening) {
      recognition.current?.stop();
      return;
    }
    const Ctor = speechRecognition();
    if (!Ctor) return;
    const rec = new Ctor();
    rec.lang = navigator.language || "en-US";
    rec.interimResults = true;
    rec.continuous = true;
    const base = text ? `${text.trim()} ` : "";
    rec.onresult = (event) => {
      let transcript = "";
      for (let i = 0; i < event.results.length; i++) transcript += event.results[i][0].transcript;
      setText(base + transcript);
      setVia("voice");
    };
    rec.onerror = (event) => setVoiceError(event.error === "not-allowed" ? "Microphone permission was denied." : `Voice input stopped: ${event.error}`);
    rec.onend = () => setListening(false);
    recognition.current = rec;
    setVoiceError(null);
    rec.start();
    setListening(true);
  }

  return (
    <form action={action} className="rounded-xl border border-line bg-surface p-4 shadow-[0_0_0_1px_rgb(76_141_255/0.04),0_20px_60px_-30px_rgb(76_141_255/0.35)]">
      <input type="hidden" name="via" value={via} />
      <textarea
        name="prompt"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          if (!listening) setVia("text");
        }}
        rows={4}
        disabled={!canRun}
        placeholder="Tell TITAN Commander what you need done…"
        className="w-full resize-none bg-transparent text-[15px] leading-relaxed text-fg placeholder:text-subtle focus:outline-none"
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) e.currentTarget.form?.requestSubmit();
        }}
      />
      {!text ? (
        <div className="mb-3 flex flex-wrap gap-2">
          {EXAMPLES.map((example) => (
            <button
              type="button"
              key={example}
              onClick={() => setText(example)}
              className="rounded-full border border-line px-3 py-1 text-[12px] text-muted transition-colors hover:border-line-strong hover:text-fg"
            >
              {example}
            </button>
          ))}
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
        <div className="w-44"><Select name="project_id" defaultValue="" className="h-8 text-[13px]" aria-label="Project">
          <option value="">No project</option>
          {projects
            .filter((p) => p.status === "active")
            .map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
        </Select></div>
        {supported ? (
          <Button
            type="button"
            variant={listening ? "danger" : "ghost"}
            size="sm"
            onClick={toggleVoice}
            aria-pressed={listening}
            title={listening ? "Stop listening" : "Speak your objective"}
          >
            {listening ? <MicOff className="size-4" /> : <Mic className="size-4" />}
            {listening ? "Listening…" : "Voice"}
          </Button>
        ) : null}
        <div className="ml-auto flex items-center gap-3">
          <span className="hidden text-[11px] text-subtle sm:inline">Ctrl/⌘ + Enter</span>
          <Button type="submit" size="sm" disabled={pending || !canRun || text.trim().length < 5}>
            <Send className={cn("size-3.5", pending && "animate-pulse")} />
            {pending ? "Sending…" : "Run objective"}
          </Button>
        </div>
      </div>
      <div className="mt-2 space-y-1">
        <FormMessage result={state} />
        {voiceError ? <p className="text-[13px] text-warning">{voiceError}</p> : null}
        {!canRun ? <p className="text-[13px] text-muted">Viewers can follow objectives but not start them.</p> : null}
      </div>
    </form>
  );
}
