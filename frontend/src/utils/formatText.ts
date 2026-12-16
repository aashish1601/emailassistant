export function formatEmailDate(isoDate: string): string {
  if (!isoDate) return "";
  const parsed = Date.parse(isoDate);
  if (Number.isNaN(parsed)) return isoDate;
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(parsed));
}

export function formatShortDate(isoDate: string): string {
  if (!isoDate) return "";
  const parsed = Date.parse(isoDate);
  if (Number.isNaN(parsed)) return isoDate.slice(0, 10);
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
  }).format(new Date(parsed));
}

export function stripMarkdownTokens(text: string): string {
  return text
    .replace(/\*\*([\s\S]+?)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1");
}
