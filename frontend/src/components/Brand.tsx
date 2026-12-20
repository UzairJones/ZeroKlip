import darkMark from "../assets/logo-dark.svg";
import lightMark from "../assets/logo-light.svg";
import { useTheme } from "../lib/theme";

/** The ZeroKlip mark: a big silver paperclip holding folded notes. `on` is the ground it sits on. */
export function Logo({ on, className = "h-10 w-10" }: { on?: "light" | "dark"; className?: string }) {
  const { dark } = useTheme();
  const ground = on ?? (dark ? "dark" : "light");
  return <img src={ground === "dark" ? darkMark : lightMark} alt="" className={className} />;
}

/** "Zero" in the text colour, "Klip" in the brand green, in Space Grotesk. */
export function Wordmark({ on, className = "text-2xl" }: { on?: "light" | "dark"; className?: string }) {
  const klip = on === "dark" ? "text-[#3ddc84]" : on === "light" ? "text-[#0b7a4b]" : "text-brand-600";
  const zero = on === "dark" ? "text-[#eaf6ef]" : on === "light" ? "text-[#0e1f17]" : "text-slate-900";
  return (
    <span className={`font-display font-bold leading-none tracking-[-0.04em] ${className}`}>
      <span className={zero}>Zero</span><span className={klip}>Klip</span>
    </span>
  );
}
