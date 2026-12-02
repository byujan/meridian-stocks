import { AlertCircle } from "lucide-react";
import { friendlyError } from "../api";

export default function ErrorAlert({ error }: { error: string }) {
  if (!error) return null;
  const { message, detail } = friendlyError(error);
  return (
    <div className="alert alert-error" role="alert">
      <AlertCircle size={18} aria-hidden="true" />
      <div>
        <p>{message}</p>
        {detail && (
          <details className="alert-detail">
            <summary>Technical details</summary>
            <code>{detail}</code>
          </details>
        )}
      </div>
    </div>
  );
}
