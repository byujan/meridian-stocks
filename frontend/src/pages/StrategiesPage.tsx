import { useEffect, useState } from "react";
import { getJSON, putJSON, type Strategy } from "../api";

export default function StrategiesPage() {
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    getJSON<Strategy[]>("/api/strategies").then((list) => {
      setStrategies(list);
      setDrafts(Object.fromEntries(list.map((s) => [s.id, s.rules.join("\n")])));
    }).catch((e) => setError(String(e)));
  }, []);

  async function save(id: string) {
    try {
      const updated = await putJSON<Strategy>(`/api/strategies/${id}`, { rules: drafts[id].split("\n") });
      setStrategies((list) => list.map((s) => (s.id === id ? updated : s)));
      setSaved(id);
    } catch (e) {
      setError(String(e));
    }
  }

  return (
    <main>
      <h2>Strategies</h2>
      <p className="muted">The Strategy Fit analyst checks each stock against these rules, one per line, in plain English.</p>
      {error && <div className="banner error">{error}</div>}
      {strategies.map((s) => (
        <div className="card" key={s.id}>
          <h3>{s.name}</h3>
          <p className="muted">{s.description}</p>
          <textarea rows={5} style={{ width: "100%" }} value={drafts[s.id] ?? ""}
            onChange={(e) => { setDrafts({ ...drafts, [s.id]: e.target.value }); setSaved(""); }} />
          <button className="primary" onClick={() => save(s.id)}>Save</button>
          {saved === s.id && <span className="muted"> Saved.</span>}
        </div>
      ))}
    </main>
  );
}
