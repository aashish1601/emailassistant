import { useState } from "react";
import {
  Eye,
  EyeOff,
  FileSpreadsheet,
  KeyRound,
  Mail,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
} from "lucide-react";

interface HeaderBarProps {
  apiKey: string;
  onApiKeyChange: (value: string) => void;
  connecting: boolean;
  syncing: boolean;
  topK: number;
  onTopKChange: (value: number) => void;
  sidebarOpen: boolean;
  onToggleSidebar: () => void;
  onConnect: () => void;
  onSync: () => void;
}

export function HeaderBar({
  apiKey,
  onApiKeyChange,
  connecting,
  syncing,
  topK,
  onTopKChange,
  sidebarOpen,
  onToggleSidebar,
  onConnect,
  onSync,
}: HeaderBarProps) {
  const [showKey, setShowKey] = useState(false);

  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-800/90 bg-[#141414] px-4 py-3 sm:px-5">
      <div className="flex items-center gap-2.5">
        <button
          type="button"
          onClick={onToggleSidebar}
          title={sidebarOpen ? "Close sidebar" : "Open sidebar"}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-neutral-800 bg-[#1c1c1c] text-neutral-300 transition hover:border-[#e6dccf]/40 hover:text-[#e6dccf]"
        >
          {sidebarOpen ? (
            <PanelLeftClose className="h-4 w-4" />
          ) : (
            <PanelLeftOpen className="h-4 w-4" />
          )}
        </button>
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#e6dccf] text-[#0d0d0d]">
          <Mail className="h-4 w-4" />
        </div>
        <h1 className="text-[15px] font-semibold tracking-tight text-white">
          SmartMail AI
        </h1>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex items-center">
          <KeyRound className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-neutral-500" />
          <input
            type={showKey ? "text" : "password"}
            value={apiKey}
            onChange={(e) => onApiKeyChange(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") onConnect();
            }}
            placeholder="Enter APP_API_KEY"
            className="w-48 rounded-lg border border-neutral-800 bg-[#1e1e1e] py-1.5 pl-8 pr-8 text-xs text-white placeholder-neutral-500 transition focus:border-[#e6dccf]/50 focus:outline-none sm:w-56"
          />
          <button
            type="button"
            onClick={() => setShowKey((prev) => !prev)}
            className="absolute right-2 text-neutral-500 transition hover:text-neutral-200"
            title={showKey ? "Hide key" : "Show key"}
          >
            {showKey ? (
              <EyeOff className="h-3.5 w-3.5" />
            ) : (
              <Eye className="h-3.5 w-3.5" />
            )}
          </button>
        </div>

        <button
          type="button"
          onClick={onConnect}
          disabled={connecting}
          className="rounded-lg bg-[#e6dccf] px-3.5 py-1.5 text-xs font-semibold text-[#0d0d0d] transition hover:bg-[#f0e9df] disabled:cursor-not-allowed disabled:opacity-40"
        >
          {connecting ? "Connecting..." : "Connect"}
        </button>

        <button
          type="button"
          onClick={onSync}
          disabled={syncing || !apiKey.trim()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-800 bg-[#1c1c1c] px-3 py-1.5 text-xs font-medium text-neutral-200 transition hover:border-[#e6dccf]/40 hover:bg-[#242424] hover:text-[#f0e9df] disabled:cursor-not-allowed disabled:opacity-40"
          title="Sync new rows from Book.xlsx"
        >
          {syncing ? (
            <RefreshCw className="h-3.5 w-3.5 animate-spin text-[#e6dccf]" />
          ) : (
            <FileSpreadsheet className="h-3.5 w-3.5 text-[#e6dccf]" />
          )}
          Sync Excel
        </button>

        <select
          value={topK}
          onChange={(e) => onTopKChange(Number(e.target.value))}
          title="Number of email sources retrieved"
          className="rounded-lg border border-neutral-800 bg-[#1c1c1c] px-2.5 py-1.5 text-xs text-neutral-200 focus:border-[#e6dccf]/50 focus:outline-none"
        >
          <option value={3}>Top 3</option>
          <option value={5}>Top 5</option>
          <option value={10}>Top 10</option>
        </select>
      </div>
    </header>
  );
}
