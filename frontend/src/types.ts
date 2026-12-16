export interface EmailRecord {
  Subject: string;
  Sender: string;
  ReceivedDate: string;
  Preview: string;
  MessageId: string;
}

export interface SourceMatch {
  distance: number;
  email: EmailRecord;
}

export interface EmailsResponse {
  total: number;
  emails: EmailRecord[];
}

export interface SyncExcelResponse {
  synced: boolean;
  new_emails: number;
  skipped_duplicates: number;
  locked?: boolean;
}

export interface AskResponse {
  question: string;
  answer: string;
  synced_new_emails: number;
  sources: SourceMatch[];
}

export interface SearchResponse {
  query: string;
  synced_new_emails: number;
  results: SourceMatch[];
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  syncedNewEmails?: number;
  sources?: SourceMatch[];
  isError?: boolean;
}
