/** Meridian mark: a circle cut by a single meridian line. Inherits the text color; the meridian uses the brass accent. */
export function LogoMark({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" className="logo-mark">
      <circle cx="12" cy="12" r="10" fill="none" stroke="currentColor" strokeWidth="1.75" />
      <path d="M12 2a5 10 0 0 0 0 20" fill="none" stroke="var(--brass)" strokeWidth="1.75" />
    </svg>
  );
}

export default function Logo() {
  return (
    <span className="logo">
      <LogoMark />
      <span className="logo-word">Meridian</span>
    </span>
  );
}
