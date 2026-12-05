import { Fragment, type ReactNode } from "react";
import type { Evidence } from "../api";

const KIND: Record<string, string> = { news: "News", filing: "Filing", price: "Price", fundamental: "Financials", market: "Market odds" };
const INLINE = /(\*\*[^*\n]+\*\*|\[[a-z]+:[^\]\s]+\])/g;

/** Light formatting for model replies: paragraphs, bullet lists, **bold**, and [source:id] citations. */
export default function Rich({ text, evidence, onSource }: { text: string; evidence: Map<string, Evidence>; onSource: (e: Evidence) => void }) {
  const inline = (s: string, key: string): ReactNode[] =>
    s.split(INLINE).map((part, i) => {
      const k = `${key}-${i}`;
      if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={k}>{part.slice(2, -2)}</strong>;
      const cite = /^\[([a-z]+:[^\]\s]+)\]$/.exec(part);
      if (cite) {
        const ev = evidence.get(cite[1]);
        return ev ? (
          <button key={k} type="button" className="source source-inline" onClick={() => onSource(ev)} title={ev.title}>
            {KIND[ev.kind] ?? "Source"}
          </button>
        ) : <span key={k} className="source-missing" title="Not one of this memo's sources">unverified source</span>;
      }
      return <Fragment key={k}>{part}</Fragment>;
    });

  return (
    <>
      {text.split(/\n{2,}/).map((block, b) => {
        const lines = block.split("\n").filter((l) => l.trim());
        if (lines.length && lines.every((l) => /^\s*([-*•]|\d+\.)\s+/.test(l))) {
          const Tag = /^\s*\d+\./.test(lines[0]) ? "ol" : "ul";
          return <Tag key={b}>{lines.map((l, i) => <li key={i}>{inline(l.replace(/^\s*([-*•]|\d+\.)\s+/, ""), `${b}-${i}`)}</li>)}</Tag>;
        }
        return <p key={b}>{lines.map((l, i) => <Fragment key={i}>{i > 0 && <br />}{inline(l, `${b}-${i}`)}</Fragment>)}</p>;
      })}
    </>
  );
}

