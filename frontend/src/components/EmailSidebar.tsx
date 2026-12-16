import { useMemo, useState } from "react";
import { Inbox, Search, X } from "lucide-react";
import type { EmailRecord } from "../types";
import { formatShortDate } from "../utils/formatText";

interface EmailSidebarProps {
  emails: EmailRecord[];
  isOpen: boolean;
  onClose: () => void;
  onSelectEmail: (email: EmailRecord) => void;
}

export function EmailSidebar({
  emails,
  isOpen,
  onClose,
  onSelectEmail,
}: EmailSidebarProps) {
  const [filter, setFilter] = useState("");

  const sortedFiltered = useMemo(() => {
    const term = filter.trim().toLowerCase();
    return emails
      .slice()
      .sort(
        (a, b) =>
          (Date.parse(b.ReceivedDate || "") || 0) -
          (Date.parse(a.ReceivedDate || "") || 0),
      )
      .filter((email) => {
        if (!term) return true;
        return (
          email.Subject.toLowerCase().includes(term) ||
          email.Sender.toLowerCase().includes(term) ||
          email.Preview.toLowerCase().includes(term)
        );
      });
  }, [emails, filter]);

  if (!isOpen) return null;

  return (
    <>
      <div
        className="fixed inset-0 z-30 bg-black/60 lg:hidden"
        onClick={onClose}
      />
      <aside className="fixed inset-y-0 left-0 z-40 flex w-80 shrink-0 flex-col border-r border-neutral-800/90 bg-[#141414] lg:static lg:z-auto">
        <div className="border-b border-neutral-800/90 p-3.5">
          <div className="mb-2.5 flex items-center justify-between text-[11px] font-medium uppercase tracking-wider text-neutral-400">
            <span className="inline-flex items-center gap-1.5">
              <Inbox className="h-3.5 w-3.5 text-[#e6dccf]" />
              Indexed Emails
            </span>
            <div className="flex items-center gap-1.5">
              <span className="rounded-md border border-[#e6dccf]/20 bg-[#1c1a17] px-2 py-0.5 text-[11px] text-[#e6dccf]">
                {emails.length}
              </span>
              <button
                type="button"
                onClick={onClose}
                title="Close sidebar"
                className="rounded-md p-1 text-neutral-400 transition hover:bg-[#22201d] hover:text-[#e6dccf]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-neutral-500" />
          <input
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter subject, sender, content..."
            className="w-full rounded-lg border border-neutral-800 bg-[#1c1c1c] py-1.5 pl-8 pr-3 text-xs text-white placeholder-neutral-500 transition focus:border-[#e6dccf]/50 focus:outline-none"
          />
        </div>
      </div>

      <div className="flex-1 space-y-1.5 overflow-y-auto p-2.5">
        {sortedFiltered.length === 0 ? (
          <p className="px-2 py-6 text-center text-xs text-neutral-500">
            {emails.length === 0
              ? "Connect with APP_API_KEY to view indexed emails."
              : "No emails match your filter."}
          </p>
        ) : (
          sortedFiltered.map((email) => (
            <button
              key={email.MessageId}
              type="button"
              onClick={() => onSelectEmail(email)}
              className="w-full rounded-xl border border-transparent bg-[#1a1a1a] p-3 text-left transition hover:border-[#e6dccf]/35 hover:bg-[#22201d]"
            >
              <div className="mb-1 flex items-start justify-between gap-2">
                <h3 className="line-clamp-1 text-xs font-medium text-white">
                  {email.Subject || "(No subject)"}
                </h3>
                <span className="shrink-0 text-[10px] font-medium text-[#d6c7b2]/80">
                  {formatShortDate(email.ReceivedDate)}
                </span>
              </div>
              <p className="mb-1 truncate text-[11px] text-neutral-400">
                {email.Sender}
              </p>
              <p className="line-clamp-2 text-[11px] leading-relaxed text-neutral-500">
                {email.Preview}
              </p>
            </button>
          ))
        )}
      </div>
      </aside>
    </>
  );
}
