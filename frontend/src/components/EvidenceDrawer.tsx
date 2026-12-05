import { useEffect, useRef } from "react";
import { ExternalLink, X } from "lucide-react";
import type { Evidence } from "../api";

const KIND_LABEL: Record<string, string> = { price: "Price data", fundamental: "Reported financials", news: "News", filing: "SEC filing", market: "Prediction market (Kalshi)" };

export default function EvidenceDrawer({ evidence, onClose }: { evidence: Evidence | null; onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!evidence) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [evidence, onClose]);

  if (!evidence) return null;
  const safeUrl = evidence.url && /^https?:\/\//.test(evidence.url) ? evidence.url : null;

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title" onClick={(e) => e.stopPropagation()}>
        <header className="drawer-head">
          <span className="drawer-kind">{KIND_LABEL[evidence.kind] ?? "Source"}</span>
          <button ref={closeRef} className="icon-btn" onClick={onClose} aria-label="Close source"><X size={18} /></button>
        </header>
        <h2 id="drawer-title">{evidence.title}</h2>
        <p className="drawer-meta"><code>{evidence.id}</code>{evidence.date && <span>{evidence.date}</span>}</p>
        <p className="drawer-body">{evidence.content}</p>
        {safeUrl && (
          <a className="btn btn-secondary" href={safeUrl} target="_blank" rel="noreferrer">
            Open original <ExternalLink size={14} aria-hidden="true" />
          </a>
        )}
      </aside>
    </div>
  );
}
