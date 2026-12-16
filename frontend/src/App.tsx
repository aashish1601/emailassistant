import { useCallback, useEffect, useState } from "react";
import { AlertCircle } from "lucide-react";
import { askEmails, fetchEmails, syncExcel } from "./api/client";
import { ChatPanel } from "./components/ChatPanel";
import { EmailModal } from "./components/EmailModal";
import { EmailSidebar } from "./components/EmailSidebar";
import { HeaderBar } from "./components/HeaderBar";
import type { ChatMessage, EmailRecord } from "./types";

const STORAGE_KEY = "smartmail_app_api_key";

export function App() {
  const [apiKey, setApiKey] = useState(
    () => localStorage.getItem(STORAGE_KEY) || "",
  );
  const [emails, setEmails] = useState<EmailRecord[]>([]);
  const [connecting, setConnecting] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [loading, setLoading] = useState(false);
  const [topK, setTopK] = useState(5);
  const [sidebarOpen, setSidebarOpen] = useState(
    () => typeof window !== "undefined" && window.innerWidth >= 1024,
  );
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [selectedEmail, setSelectedEmail] = useState<EmailRecord | null>(null);
  const [draftText, setDraftText] = useState("");
  const [banner, setBanner] = useState<{ text: string; isError: boolean } | null>(
    null,
  );

  const loadInbox = useCallback(
    async (keyOverride?: string) => {
      const keyToUse = (keyOverride ?? apiKey).trim();
      if (!keyToUse) return;
      setConnecting(true);
      try {
        const data = await fetchEmails(keyToUse);
        setEmails(data.emails);
        localStorage.setItem(STORAGE_KEY, keyToUse);
        setBanner(null);
      } catch (err) {
        setBanner({
          text: err instanceof Error ? err.message : "Failed to connect",
          isError: true,
        });
      } finally {
        setConnecting(false);
      }
    },
    [apiKey],
  );

  useEffect(() => {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved) {
      loadInbox(saved);
    }
    // Load once on startup if a saved key exists
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSync = async () => {
    setSyncing(true);
    try {
      const res = await syncExcel(apiKey);
      await loadInbox();
      if (res.locked) {
        setBanner({
          text: "Book.xlsx is currently open in Excel. Close Excel and click Sync Excel again.",
          isError: false,
        });
      } else if (res.new_emails > 0) {
        setBanner({
          text: `Synced +${res.new_emails} new email(s) from Book.xlsx.`,
          isError: false,
        });
      } else {
        setBanner({
          text: "Already up to date with Book.xlsx.",
          isError: false,
        });
      }
    } catch (err) {
      setBanner({
        text: err instanceof Error ? err.message : "Sync failed",
        isError: true,
      });
    } finally {
      setSyncing(false);
    }
  };

  const handleSend = async (prompt: string) => {
    const userMsg: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: prompt,
    };
    setMessages((prev) => [...prev, userMsg]);
    setLoading(true);
    setBanner(null);

    try {
      const res = await askEmails(apiKey, prompt, topK);
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: res.answer,
          syncedNewEmails: res.synced_new_emails,
          sources: res.sources,
        },
      ]);
      if (res.synced_new_emails > 0) {
        await loadInbox();
      }
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : "Request failed";
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: errMsg,
          isError: true,
        },
      ]);
      setBanner({ text: errMsg, isError: true });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex h-screen flex-col bg-[#0d0d0d] text-[#ececec]">
      <HeaderBar
        apiKey={apiKey}
        onApiKeyChange={setApiKey}
        connecting={connecting}
        syncing={syncing}
        topK={topK}
        onTopKChange={setTopK}
        sidebarOpen={sidebarOpen}
        onToggleSidebar={() => setSidebarOpen((prev) => !prev)}
        onConnect={() => loadInbox()}
        onSync={handleSync}
      />

      {banner && (
        <div
          className={`flex items-center gap-2 border-b px-5 py-2 text-xs ${
            banner.isError
              ? "border-red-500/30 bg-red-950/30 text-red-200"
              : "border-neutral-800 bg-[#171717] text-neutral-300"
          }`}
        >
          <AlertCircle className="h-3.5 w-3.5 shrink-0" />
          <span>{banner.text}</span>
        </div>
      )}

      <div className="flex min-h-0 flex-1">
        <EmailSidebar
          emails={emails}
          isOpen={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
          onSelectEmail={setSelectedEmail}
        />
        <ChatPanel
          messages={messages}
          loading={loading}
          onSend={handleSend}
          onClear={() => setMessages([])}
          onSelectEmail={setSelectedEmail}
          draftText={draftText}
          onDraftConsumed={() => setDraftText("")}
        />
      </div>

      <EmailModal
        email={selectedEmail}
        onClose={() => setSelectedEmail(null)}
        onAskAbout={(email) =>
          setDraftText(`Summarize the email with subject "${email.Subject}"`)
        }
      />
    </div>
  );
}

export default App;
