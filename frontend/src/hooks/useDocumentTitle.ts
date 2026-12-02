import { useEffect } from "react";

export function useDocumentTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} | Meridian` : "Meridian";
  }, [title]);
}

/** Fired whenever a memo is saved, so the sidebar's recent list refreshes. */
export const MEMOS_CHANGED = "meridian:memos-changed";
export const notifyMemosChanged = () => window.dispatchEvent(new Event(MEMOS_CHANGED));
