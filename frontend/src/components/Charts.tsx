import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export function PriceChart({ data }: { data: { date: string; close: number }[] }) {
  if (!data.length) return <p className="muted">No price data.</p>;
  return (
    <ResponsiveContainer width="100%" height={220}>
      <LineChart data={data}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
        <XAxis dataKey="date" minTickGap={40} fontSize={11} />
        <YAxis domain={["auto", "auto"]} fontSize={11} width={50} />
        <Tooltip />
        <Line type="monotone" dataKey="close" stroke="#2563eb" dot={false} strokeWidth={2} />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function SentimentChart({ data }: { data: { date: string; score: number; n: number }[] }) {
  if (!data.length) return <p className="muted">No scored news.</p>;
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
        <XAxis dataKey="date" minTickGap={30} fontSize={11} />
        <YAxis domain={[-1, 1]} fontSize={11} width={40} />
        <ReferenceLine y={0} stroke="#9ca3af" />
        <Tooltip />
        <Bar dataKey="score" fill="#7c3aed" />
      </BarChart>
    </ResponsiveContainer>
  );
}
