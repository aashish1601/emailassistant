import { stripMarkdownTokens } from "../utils/formatText";

interface FormattedAnswerProps {
  text: string;
}

type Block =
  | { type: "heading"; text: string }
  | { type: "paragraph"; text: string }
  | { type: "ordered"; number: string; text: string; bullets: string[] }
  | { type: "bulletList"; items: string[] };

export function FormattedAnswer({ text }: FormattedAnswerProps) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed) continue;

    const cleanLine = stripMarkdownTokens(trimmed);
    const headingMatch = cleanLine.match(/^#{1,4}\s+(.*)$/);
    if (headingMatch) {
      blocks.push({ type: "heading", text: headingMatch[1] });
      continue;
    }

    const orderedMatch = cleanLine.match(/^(\d+)\.\s+(.*)$/);
    if (orderedMatch) {
      blocks.push({
        type: "ordered",
        number: orderedMatch[1],
        text: orderedMatch[2],
        bullets: [],
      });
      continue;
    }

    const bulletMatch = cleanLine.match(/^[-*]\s+(.*)$/);
    if (bulletMatch) {
      const prev = blocks[blocks.length - 1];
      if (prev && prev.type === "ordered") {
        prev.bullets.push(bulletMatch[1]);
      } else if (prev && prev.type === "bulletList") {
        prev.items.push(bulletMatch[1]);
      } else {
        blocks.push({ type: "bulletList", items: [bulletMatch[1]] });
      }
      continue;
    }

    if (cleanLine.endsWith(":") && cleanLine.length <= 70) {
      blocks.push({ type: "heading", text: cleanLine });
      continue;
    }

    blocks.push({ type: "paragraph", text: cleanLine });
  }

  return (
    <div className="space-y-2.5 text-sm leading-relaxed text-[#ececec]">
      {blocks.map((block, idx) => {
        if (block.type === "heading") {
          return (
            <h4 key={idx} className="pt-1 text-sm font-semibold text-[#e6dccf]">
              {block.text}
            </h4>
          );
        }

        if (block.type === "ordered") {
          return (
            <div
              key={idx}
              className="rounded-xl border border-neutral-800 bg-[#141414] px-3.5 py-2.5"
            >
              <div className="flex items-baseline gap-2.5 font-medium text-white">
                <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-[#e6dccf]/35 bg-[#e6dccf]/15 text-[11px] font-semibold text-[#e6dccf]">
                  {block.number}
                </span>
                <span>{block.text}</span>
              </div>
              {block.bullets.length > 0 && (
                <ul className="mt-1.5 space-y-1 pl-7 text-xs text-neutral-400">
                  {block.bullets.map((b, bIdx) => (
                    <li key={bIdx} className="list-disc">
                      {b}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        }

        if (block.type === "bulletList") {
          return (
            <ul key={idx} className="space-y-1 pl-5 text-neutral-300">
              {block.items.map((item, iIdx) => (
                <li key={iIdx} className="list-disc">
                  {item}
                </li>
              ))}
            </ul>
          );
        }

        return (
          <p key={idx} className="text-neutral-200">
            {block.text}
          </p>
        );
      })}
    </div>
  );
}
