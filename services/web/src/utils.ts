import type { PipelineEvent } from './api';

export const usd = (n: number | null | undefined, digits = 2) =>
  n === null || n === undefined || Number.isNaN(n)
    ? '-'
    : '$' + Number(n).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const pct = (n: number | null | undefined, digits = 1) => (n === null || n === undefined ? '-' : `${Number(n).toFixed(digits)}%`);

export const usdTiny = (n: number | null | undefined) => (n === null || n === undefined ? '-' : '$' + Number(n).toFixed(n < 0.01 ? 5 : 4));

export const CATEGORY_COLORS: Record<string, string> = {
  Groceries: '#34d399',
  Transport: '#60a5fa',
  Dining: '#fbbf24',
  Shopping: '#c084fc',
  Bills: '#fb7185',
  Entertainment: '#22d3ee',
  Other: '#94a3b8',
};
export const catColor = (c: string) => CATEGORY_COLORS[c] ?? '#94a3b8';

export const shortDate = (iso: string) => {
  if (!iso) return '';
  const d = new Date(iso.length === 10 ? iso + 'T00:00:00' : iso);
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
};

export const clock = (iso: string) => {
  const d = new Date(iso);
  const p = (x: number, n = 2) => String(x).padStart(n, '0');
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}.${p(d.getMilliseconds(), 3)}`;
};

export const relTime = (iso: string) => {
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
};

export type Tone = 'emerald' | 'amber' | 'rose' | 'sky' | 'violet' | 'slate';

const GREEN = new Set(['SIGNATURE_OK', 'TXN_STORED', 'RECONCILED', 'FACTCHECK_PASSED', 'GUARD_PASSED', 'INSIGHT_READY', 'DUPLICATE_REJECTED']);
const BLUE = new Set(['GEMINI_CALL', 'CHAT_QUESTION', 'CHAT_ANSWER', 'INTENT_DETECTED', 'AGGREGATES_READY']);
const RED_TYPES = new Set(['FACTCHECK_FAILED', 'GUARD_BLOCKED', 'SIGNATURE_INVALID', 'RECONCILE_ERROR', 'GUARD_ERROR']);

export function eventTone(e: PipelineEvent): Tone {
  if (e.level === 'error' || RED_TYPES.has(e.type)) return 'rose';
  if (e.level === 'warn') return 'amber';
  if (GREEN.has(e.type)) return 'emerald';
  if (BLUE.has(e.type)) return 'sky';
  if (e.type.startsWith('INSIGHT') || e.type.startsWith('TRUST') || e.type === 'REGENERATING' || e.type === 'FALLBACK_TEMPLATE') return 'violet';
  if (e.level === 'debug') return 'slate';
  return 'slate';
}

export const EVENT_GROUPS: Record<string, string[]> = {
  Ingest: ['WEBHOOK_RECEIVED', 'SIGNATURE_OK', 'SIGNATURE_INVALID', 'TXN_STORED', 'DUPLICATE_BLOCKED', 'SUSPECTED_DUPLICATE', 'DUPLICATE_CONFIRMED', 'DUPLICATE_REJECTED', 'MANUAL_TXN'],
  Reconcile: ['GAP_DETECTED', 'RECONCILE_STARTED', 'RECONCILED', 'RECONCILE_OK', 'LEDGER_EXTRA', 'RECONCILE_ERROR'],
  Categories: ['CATEGORIZED', 'CATEGORY_CORRECTED', 'RULE_LEARNED', 'RECATEGORIZED'],
  'AI Insights': ['INSIGHT_REQUESTED', 'TRUST_CHECK', 'AGGREGATES_READY', 'GEMINI_CALL', 'FACTCHECK_PASSED', 'FACTCHECK_FAILED', 'REGENERATING', 'FALLBACK_TEMPLATE', 'INSIGHT_READY'],
  'AI Chat': ['CHAT_QUESTION', 'GUARD_PASSED', 'GUARD_BLOCKED', 'GUARD_ERROR', 'INTENT_DETECTED', 'CHAT_ANSWER', 'RATE_LIMITED'],
  System: ['TESTCASE_STARTED', 'TESTCASE_FINISHED', 'DEMO_RESET', 'STARTUP'],
};

export const toneClasses: Record<Tone, { text: string; bg: string; border: string; dot: string }> = {
  emerald: { text: 'text-emerald-300', bg: 'bg-emerald-500/10', border: 'border-emerald-500/30', dot: 'bg-emerald-400' },
  amber: { text: 'text-amber-300', bg: 'bg-amber-500/10', border: 'border-amber-500/30', dot: 'bg-amber-400' },
  rose: { text: 'text-rose-300', bg: 'bg-rose-500/10', border: 'border-rose-500/30', dot: 'bg-rose-400' },
  sky: { text: 'text-sky-300', bg: 'bg-sky-500/10', border: 'border-sky-500/30', dot: 'bg-sky-400' },
  violet: { text: 'text-violet-300', bg: 'bg-violet-500/10', border: 'border-violet-500/30', dot: 'bg-violet-400' },
  slate: { text: 'text-slate-300', bg: 'bg-slate-500/10', border: 'border-slate-500/25', dot: 'bg-slate-400' },
};

export const trustTone = (s: string): Tone => (s === 'complete' ? 'emerald' : s === 'partial' ? 'amber' : 'slate');

export const cx = (...a: (string | false | null | undefined)[]) => a.filter(Boolean).join(' ');
