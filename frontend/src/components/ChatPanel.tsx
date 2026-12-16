import { useEffect, useRef, useState } from "react";
import { ArrowUp, Loader2, Sparkles, Trash2 } from "lucide-react";
import type { ChatMessage, EmailRecord } from "../types";
import { ChatMessageBubble } from "./ChatMessageBubble";

interface ChatPanelProps {
  messages: ChatMessage[];
  loading: boolean;
  onSend: (query: string) => void;
  onClear: () => void;
  onSelectEmail: (email: EmailRecord) => void;
  draftText: string;
  onDraftConsumed: () => void;
}

const STARTER_PROMPTS = [
  "Summarize the latest emails.",
  "What action items or deadlines are mentioned?",
  "How many rounds?",
  "Any cybersecurity or API guidelines?",
];

const THINKING_PHRASES = [
  "Rummaging through dispatches...",
  "Scrutinizing inbox threads...",
  "Foraging across email records...",
  "Sleuthing through FAISS vectors...",
  "Excavating buried context...",
  "Triangulating matching threads...",
  "Sifting through recent mail...",
  "Pondering email nuances...",
  "Distilling key takeaways...",
  "Crystallizing your answer...",
];

export function ChatPanel({
  messages,
  loading,
  onSend,
  onClear,
  onSelectEmail,
  draftText,
  onDraftConsumed,
}: ChatPanelProps) {
  const [input, setInput] = useState("");
  const [phraseIdx, setPhraseIdx] = useState(0);
  const endRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (!loading) return;
    setPhraseIdx(Math.floor(Math.random() * THINKING_PHRASES.length));
    const timer = window.setInterval(() => {
      setPhraseIdx((prev) => (prev + 1) % THINKING_PHRASES.length);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [loading]);

  useEffect(() => {
    if (draftText) {
      setInput(draftText);
      onDraftConsumed();
      textareaRef.current?.focus();
    }
  }, [draftText, onDraftConsumed]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const handleSubmit = (e?: React.FormEvent) => {
    e?.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || loading) return;
    setInput("");
    onSend(trimmed);
  };

  const isEmpty = messages.length === 0;

  const composer = (
    <form
      onSubmit={handleSubmit}
      className={`w-full ${isEmpty ? "max-w-2xl" : "mx-auto max-w-3xl"}`}
    >
      <div className="flex items-end gap-2 rounded-3xl border border-neutral-800 bg-[#1a1a1a] px-4 py-2.5 shadow-2xl shadow-black/70 transition focus-within:border-[#e6dccf]/45">
        <textarea
          ref={textareaRef}
          rows={1}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSubmit();
            }
          }}
          placeholder="Ask anything about your emails..."
          className="max-h-36 min-h-[28px] flex-1 resize-none bg-transparent py-1.5 text-sm text-[#f4f4f0] placeholder-neutral-500 focus:outline-none"
        />

        {!isEmpty && (
          <button
            type="button"
            onClick={onClear}
            title="New chat"
            className="mb-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-neutral-400 transition hover:bg-[#2a2a2a] hover:text-[#f4f4f0]"
          >
            <Trash2 className="h-4 w-4" />
          </button>
        )}

        <button
          type="submit"
          disabled={loading || !input.trim()}
          title="Send message"
          className="mb-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#e6dccf] text-[#0d0d0d] transition hover:bg-[#f0e9df] disabled:cursor-not-allowed disabled:bg-neutral-800 disabled:text-neutral-500"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <ArrowUp className="h-4 w-4" />
          )}
        </button>
      </div>
    </form>
  );

  if (isEmpty) {
    return (
      <main className="flex min-w-0 flex-1 flex-col items-center justify-center bg-[#0d0d0d] px-4 py-8">
        <div className="flex w-full max-w-2xl flex-col items-center text-center">
          <div className="mb-4 flex h-11 w-11 items-center justify-center rounded-2xl border border-[#e6dccf]/25 bg-[#1c1a17] text-[#e6dccf]">
            <Sparkles className="h-5 w-5" />
          </div>
          <h2 className="mb-6 text-2xl font-semibold tracking-tight text-white sm:text-3xl">
            What can I find in your inbox?
          </h2>

          {composer}

          <div className="mt-5 flex flex-wrap justify-center gap-2">
            {STARTER_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                onClick={() => onSend(prompt)}
                className="rounded-full border border-neutral-800 bg-[#171717] px-3.5 py-1.5 text-xs font-medium text-neutral-300 transition hover:border-[#e6dccf]/40 hover:bg-[#22201d] hover:text-[#f0e9df]"
              >
                {prompt}
              </button>
            ))}
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className="relative flex min-w-0 flex-1 flex-col bg-[#0d0d0d]">
      <div className="flex-1 space-y-5 overflow-y-auto px-4 pb-32 pt-6 sm:px-6">
        {messages.map((msg) => (
          <ChatMessageBubble
            key={msg.id}
            message={msg}
            onSelectEmail={onSelectEmail}
          />
        ))}

        {loading && (
          <div className="mx-auto flex w-full max-w-3xl items-center gap-2.5 text-xs font-medium text-[#d6c7b2]">
            <Loader2 className="h-4 w-4 animate-spin text-[#e6dccf]" />
            <span className="animate-pulse">{THINKING_PHRASES[phraseIdx]}</span>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-[#0d0d0d]/95 px-4 pb-5 pt-3 backdrop-blur-sm sm:px-6">
        <div className="pointer-events-auto">{composer}</div>
      </div>
    </main>
  );
}
