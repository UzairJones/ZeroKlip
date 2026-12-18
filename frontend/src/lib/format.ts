// Formatting for South Africa: "R 1 234 567.89", ISO dates, SAST times.

export function toNumber(value: unknown): number {
  if (value === null || value === undefined || value === "") return 0;
  const n = typeof value === "number" ? value : Number(String(value).replace(/\s/g, ""));
  return Number.isFinite(n) ? n : 0;
}

function group(whole: string): string {
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
}

export function fmtNumber(value: unknown, places = 2): string {
  if (value === null || value === undefined || value === "") return "";
  const n = toNumber(value);
  const [whole, fraction] = Math.abs(n).toFixed(places).split(".");
  return `${n < 0 ? "-" : ""}${group(whole)}${fraction ? "." + fraction : ""}`;
}

export function fmtMoney(value: unknown, currency = "ZAR"): string {
  if (value === null || value === undefined || value === "") return "";
  const n = toNumber(value);
  const symbol = currency === "ZAR" ? "R" : currency;
  const [whole, fraction] = Math.abs(n).toFixed(2).split(".");
  return `${n < 0 ? "-" : ""}${symbol} ${group(whole)}.${fraction}`;
}

export function fmtDate(value?: string | null): string {
  if (!value) return "";
  return value.slice(0, 10);
}

const sast = new Intl.DateTimeFormat("en-ZA", {
  timeZone: "Africa/Johannesburg", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  hour12: false,
});
export function fmtDateTime(value?: string | null): string {
  if (!value) return "";
  const parts = Object.fromEntries(sast.formatToParts(new Date(value)).map((p) => [p.type, p.value]));
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
}

export function today(): string {
  const now = new Date();
  const local = new Date(now.getTime() + 2 * 3600 * 1000); // SAST (UTC+2, no daylight saving)
  return local.toISOString().slice(0, 10);
}

export function addDays(date: string, days: number): string {
  const d = new Date(date + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export function monthStart(date = today()): string {
  return date.slice(0, 8) + "01";
}

/** Cents arithmetic for on-screen totals (the server recalculates authoritatively). */
export function cents(value: unknown): number {
  return Math.round(toNumber(value) * 100);
}
export function fromCents(value: number): string {
  return (value / 100).toFixed(2);
}

export const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
  "October", "November", "December"];

export function titleCase(value: string): string {
  return value.toLowerCase().replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}
