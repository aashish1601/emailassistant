import { Sparkles, X } from "lucide-react";
import type { EmailRecord } from "../types";
import { formatEmailDate } from "../utils/formatText";

interface EmailModalProps {
  email: EmailRecord | null;
  onClose: () => void;
  onAskAbout: (email: EmailRecord) => void;
}

export function EmailModal({ email, onClose, onAskAbout }: EmailModalProps) {
  if (!email) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl rounded-2xl border border-neutral-800 bg-[#171717] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 border-b border-neutral-800 px-6 py-4">
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-white">
              {email.Subject || "(No subject)"}
            </h2>
            <p className="mt-1 text-xs text-neutral-400">
              From <span className="text-[#e6dccf]">{email.Sender}</span> ·{" "}
              {formatEmailDate(email.ReceivedDate)}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-neutral-400 transition hover:bg-neutral-800 hover:text-neutral-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-[55vh] overflow-y-auto px-6 py-4">
          <p className="whitespace-pre-wrap text-sm leading-relaxed text-neutral-200">
            {email.Preview || "(No preview text)"}
          </p>
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-neutral-800 px-6 py-3.5">
          <span className="truncate text-[11px] text-neutral-500">
            ID: {email.MessageId}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-neutral-800 bg-[#1f1f1f] px-3 py-1.5 text-xs font-medium text-neutral-300 transition hover:bg-[#2a2a2a]"
            >
              Close
            </button>
            <button
              type="button"
              onClick={() => {
                onAskAbout(email);
                onClose();
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#e6dccf] px-3.5 py-1.5 text-xs font-semibold text-[#0d0d0d] transition hover:bg-[#f0e9df]"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Summarize with AI
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
