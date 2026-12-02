import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useThemeColors } from "../hooks/useThemeColors";

const shortDate = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" });
const tooltipStyle = { borderRadius: 8, border: "1px solid var(--line)", background: "var(--surface)", color: "var(--text)", fontSize: 13 };

export function PriceChart({ data }: { data: { date: string; close: number }[] }) {
  const c = useThemeColors();
  if (!data.length) return <p className="chart-empty">No price history for this date.</p>;
  return (
    <ResponsiveContainer width="100%" height={220}>
      <AreaChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <defs>
          <linearGradient id="priceFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={c["--chart-fill"]} stopOpacity={0.35} />
            <stop offset="100%" stopColor={c["--chart-fill"]} stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke={c["--chart-grid"]} vertical={false} />
        <XAxis dataKey="date" tickFormatter={shortDate} minTickGap={48} tick={{ fill: c["--chart-axis"], fontSize: 12 }} tickLine={false} axisLine={false} />
        <YAxis domain={["auto", "auto"]} tick={{ fill: c["--chart-axis"], fontSize: 12 }} tickLine={false} axisLine={false} width={48}
          tickFormatter={(v: number) => `$${Math.round(v)}`} />
        <Tooltip contentStyle={tooltipStyle} labelFormatter={(l) => shortDate(String(l))}
          formatter={(v) => [`$${Number(v).toFixed(2)}`, "Close"]} />
        <Area type="monotone" dataKey="close" stroke={c["--chart-line"]} strokeWidth={2} fill="url(#priceFill)" />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function SentimentChart({ data }: { data: { date: string; score: number; n: number }[] }) {
  const c = useThemeColors();
  if (!data.length) return <p className="chart-empty">No scored news in the 30 days before this date.</p>;
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={c["--chart-grid"]} vertical={false} />
        <XAxis dataKey="date" tickFormatter={shortDate} minTickGap={32} tick={{ fill: c["--chart-axis"], fontSize: 12 }} tickLine={false} axisLine={false} />
        <YAxis domain={[-1, 1]} ticks={[-1, 0, 1]} tick={{ fill: c["--chart-axis"], fontSize: 12 }} tickLine={false} axisLine={false} width={32} />
        <ReferenceLine y={0} stroke={c["--chart-axis"]} />
        <Tooltip contentStyle={tooltipStyle} labelFormatter={(l) => shortDate(String(l))}
          formatter={(v, _n, p) => [`${Number(v).toFixed(2)} across ${(p.payload as { n: number }).n} articles`, "Sentiment"]} />
        <Bar dataKey="score" radius={[3, 3, 3, 3]}>
          {data.map((d) => <Cell key={d.date} fill={d.score >= 0 ? c["--bull"] : c["--bear"]} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
