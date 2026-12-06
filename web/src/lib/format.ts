/** Shared formatting helpers: Indian digit grouping, rupee sign, IST dates, countdowns. */
export const RUPEE = '\u20B9';

/** Indian grouping: 50299000 -> "5,02,99,000". */
export function groupIndian(n: number): string {
  const neg = n < 0;
  const [int, frac] = Math.abs(Math.round(n * 100) / 100).toString().split('.');
  let out: string;
  if (int.length <= 3) out = int;
  else {
    const last3 = int.slice(-3);
    const rest = int.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',');
    out = `${rest},${last3}`;
  }
  return `${neg ? '-' : ''}${out}${frac ? '.' + frac : ''}`;
}

export function formatInr(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return '\u2014';
  return `${RUPEE}${groupIndian(n)}`;
}

/** Compact lakh/crore form: 50299000 -> "5.03 crore", 1250000 -> "12.5 lakh". */
export function formatInrCompact(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return '\u2014';
  const abs = Math.abs(n);
  const sign = n < 0 ? '-' : '';
  const trim = (x: number) => x.toFixed(2).replace(/\.?0+$/, '');
  if (abs >= 1e7) return `${sign}${RUPEE}${trim(abs / 1e7)} crore`;
  if (abs >= 1e5) return `${sign}${RUPEE}${trim(abs / 1e5)} lakh`;
  return `${sign}${RUPEE}${groupIndian(abs)}`;
}

export function formatNum(n: number | null | undefined): string {
  return n == null ? '\u2014' : groupIndian(n);
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const istFmt = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata', year: 'numeric', month: 'numeric', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

function istParts(iso: string) {
  const p: Record<string, string> = {};
  for (const x of istFmt.formatToParts(new Date(iso))) p[x.type] = x.value;
  return p;
}

/** "05 Dec 2026" in IST. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '\u2014';
  const p = istParts(iso);
  return `${p.day} ${MONTHS[Number(p.month) - 1]} ${p.year}`;
}
/** "14:30 IST" */
export function formatTime(iso: string | null | undefined): string {
  if (!iso) return '\u2014';
  const p = istParts(iso);
  return `${p.hour}:${p.minute} IST`;
}
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '\u2014';
  return `${formatDate(iso)}, ${formatTime(iso)}`;
}

/** Remaining time as a short phrase: "5 h 12 m", "42 m", "1 d 3 h", "Due now". */
export function formatCountdown(seconds: number | null | undefined): string {
  if (seconds == null) return '';
  if (seconds <= 0) return 'Due now';
  const m = Math.floor(seconds / 60);
  if (m < 1) return 'under 1 m';
  const d = Math.floor(m / 1440);
  const h = Math.floor((m % 1440) / 60);
  const mm = m % 60;
  if (d > 0) return `${d} d ${h} h`;
  if (h > 0) return `${h} h ${mm} m`;
  return `${mm} m`;
}

/** Seconds left from an ISO deadline relative to now. */
export function secondsUntil(iso: string | null | undefined, now: number = Date.now()): number | null {
  if (!iso) return null;
  return Math.floor((new Date(iso).getTime() - now) / 1000);
}

export function formatRelative(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return '\u2014';
  const s = Math.floor((now - new Date(iso).getTime()) / 1000);
  if (s < 0) return `in ${formatCountdown(-s)}`;
  if (s < 60) return 'just now';
  return `${formatCountdown(s)} ago`;
}
