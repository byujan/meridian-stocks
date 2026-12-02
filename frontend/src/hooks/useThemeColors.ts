import { useEffect, useState } from "react";

const NAMES = ["--chart-line", "--chart-fill", "--chart-grid", "--chart-axis", "--bull", "--bear"] as const;
type Colors = Record<(typeof NAMES)[number], string>;

function read(): Colors {
  const style = getComputedStyle(document.documentElement);
  return Object.fromEntries(NAMES.map((n) => [n, style.getPropertyValue(n).trim()])) as Colors;
}

/** Chart libraries need literal colors, so resolve the CSS tokens and follow light/dark changes. */
export function useThemeColors(): Colors {
  const [colors, setColors] = useState<Colors>(read);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const update = () => setColors(read());
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);
  return colors;
}
