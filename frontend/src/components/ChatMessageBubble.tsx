import { useState } from "react";
import { Check, ChevronDown, ChevronRight, Copy, Sparkles } from "lucide-react";
import type { ChatMessage, EmailRecord } from "../types";
import { formatEmailDate } from "../utils/formatText";
import { FormattedAnswer } from "./FormattedAnswer";

interface ChatMessageBubbleProps {
  message: ChatMessage;
  onSelectEmail: (email: EmailRecord) => void;
}

export function ChatMessageBubble({
  message,
  onSelectEmail,
}: ChatMessageBubbleProps) {
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  if (message.role === "user") {
    return (
      <div className="mx-auto flex w-full max-w-3xl justify-end">
        <div className="max-w-[80%] rounded-3xl bg-[#272420] border border-[#e6dccf]/15 px-4 py-2.5 text-sm leading-relaxed text-white">
          <p className="whitespace-pre-wrap">{message.content}</p>
        </div>
      </div>
    );
  }

  const handleCopy = () => {
    navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col items-start gap-2">
      {typeof message.syncedNewEmails === "number" &&
        message.syncedNewEmails > 0 && (
          <span className="inline-flex items-center gap-1 rounded-full border border-[#e6dccf]/25 bg-[#1c1a17] px-2.5 py-0.5 text-[11px] font-medium text-[#e6dccf]">
            <Sparkles className="h-3 w-3 text-[#e6dccf]" />
            Auto-synced +{message.syncedNewEmails} new email(s) from Excel
          </span>
        )}

      <div
        className={`group relative w-full max-w-[94%] rounded-2xl border px-4 py-3.5 ${
          message.isError
            ? "border-red-500/30 bg-red-950/30 text-red-200"
            : "border-neutral-800/90 bg-[#181818]"
        }`}
      >
        {!message.isError && (
          <button
            type="button"
            onClick={handleCopy}
            className="absolute right-3 top-3 inline-flex items-center gap-1 rounded-md border border-neutral-800 bg-[#222222] px-2 py-1 text-[11px] text-neutral-300 opacity-0 transition hover:bg-[#2c2c2c] group-hover:opacity-100"
            title="Copy answer"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-[#e6dccf]" />
                Copied
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                Copy
              </>
            )}
          </button>
        )}

        {message.isError ? (
          <p className="text-sm">{message.content}</p>
        ) : (
          <FormattedAnswer text={message.content} />
        )}
      </div>

      {message.sources && message.sources.length > 0 && (
        <div className="w-full max-w-[94%] rounded-xl border border-neutral-800/90 bg-[#141414] px-3.5 py-2">
          <button
            type="button"
            onClick={() => setSourcesOpen((prev) => !prev)}
            className="flex w-full items-center justify-between text-xs font-medium text-neutral-300 transition hover:text-[#f4f4f0]"
          >
            <span className="inline-flex items-center gap-1.5">
              {sourcesOpen ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" />
              )}
              Sources ({message.sources.length} matched email
              {message.sources.length === 1 ? "" : "s"})
            </span>
          </button>

          {sourcesOpen && (
            <div className="mt-2.5 space-y-2 border-t border-neutral-800 pt-2.5">
              {message.sources.map((src) => (
                <button
                  key={src.email.MessageId}
                  type="button"
                  onClick={() => onSelectEmail(src.email)}
                  className="w-full rounded-lg border border-neutral-800 bg-[#1b1b1b] p-2.5 text-left transition hover:border-[#e6dccf]/40 hover:bg-[#22201d]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-medium text-white">
                      {src.email.Subject || "(No subject)"}
                    </span>
                    <span className="shrink-0 rounded border border-[#e6dccf]/20 bg-[#141414] px-1.5 py-0.5 text-[10px] text-[#d6c7b2]">
                      dist: {src.distance.toFixed(3)}
                    </span>
                  </div>
                  <p className="mt-0.5 truncate text-[11px] text-neutral-400">
                    {src.email.Sender} · {formatEmailDate(src.email.ReceivedDate)}
                  </p>
                  <p className="mt-1 line-clamp-2 text-[11px] text-neutral-500">
                    {src.email.Preview}
                  </p>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
