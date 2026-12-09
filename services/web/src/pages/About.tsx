import type { ReactNode } from 'react';
import { ArrowDown, ArrowRight, BadgeCheck, Database, Landmark, Lock, Repeat, Server, ShieldCheck, Sparkles, MessageSquare, Tags, Copy, Cpu, Radio, Globe } from 'lucide-react';
import { Card, PageHeader, SectionTitle } from '../components/ui';
import { cx } from '../utils';

function Box({ icon, title, sub, tone = 'slate', className }: { icon?: ReactNode; title: string; sub?: string; tone?: 'emerald' | 'sky' | 'violet' | 'amber' | 'rose' | 'slate'; className?: string }) {
  const tones = {
    emerald: 'border-emerald-400/35 bg-emerald-400/[0.07] text-emerald-200',
    sky: 'border-sky-400/35 bg-sky-400/[0.07] text-sky-200',
    violet: 'border-violet-400/35 bg-violet-400/[0.07] text-violet-200',
    amber: 'border-amber-400/35 bg-amber-400/[0.07] text-amber-200',
    rose: 'border-rose-400/35 bg-rose-400/[0.07] text-rose-200',
    slate: 'border-white/10 bg-white/[0.04] text-slate-200',
  };
  return (
    <div className={cx('rounded-xl border px-3.5 py-2.5 transition hover:-translate-y-0.5 hover:shadow-lg', tones[tone], className)}>
      <div className="flex items-center gap-2 text-sm font-semibold">{icon}{title}</div>
      {sub && <div className="mt-0.5 text-[11px] leading-snug opacity-70">{sub}</div>}
    </div>
  );
}
const Arrow = () => <ArrowRight className="h-5 w-5 shrink-0 text-slate-600" />;
const ArrowD = () => <ArrowDown className="mx-auto h-5 w-5 shrink-0 text-slate-600" />;
const ic = 'h-4 w-4';

function Numbers({ n, label, tone }: { n: string; label: string; tone: string }) {
  return (
    <div className="rounded-2xl border border-white/[0.07] bg-white/[0.03] p-5 text-center">
      <div className={cx('text-4xl font-extrabold tracking-tight', tone)}>{n}</div>
      <div className="mt-1 text-xs text-slate-400">{label}</div>
    </div>
  );
}

export default function About() {
  return (
    <div>
      <PageHeader
        title="How it works"
        subtitle="Reliable data → trustworthy AI → retention. One Trusted Ledger feeds both Genesis's AI Insights (push) and our AI Finance Chat (pull)."
      />

      <div className="mb-6 grid grid-cols-1 gap-4 md:grid-cols-4">
        <Numbers n="27%" label="amount errors in AI insights on incomplete data" tone="text-rose-300" />
        <Numbers n="4%" label="amount errors when data is complete" tone="text-emerald-300" />
        <Numbers n="3" label="data failures: duplicates, sync gaps, wrong categories" tone="text-amber-300" />
        <Numbers n="missing_transactions" label="a top churn reason in cancellations" tone="text-sky-300" />
      </div>

      <Card className="p-6">
        <SectionTitle title="Architecture" icon={<Server className="h-4 w-4" />} />

        {/* Row 1: ingest */}
        <div className="grid grid-cols-1 items-center gap-3 lg:grid-cols-[1fr_auto_1.4fr_auto_1fr]">
          <Box icon={<Landmark className={ic} />} title="Mock bank" sub="source of truth · chaos panel: duplicate, drop webhook, wrong category" tone="amber" />
          <div className="flex flex-col items-center text-[10px] uppercase tracking-wider text-slate-500"><Arrow /><span>signed webhook<br />HMAC-SHA256 + replay window</span></div>
          <div className="space-y-2 rounded-2xl border border-emerald-400/25 bg-emerald-400/[0.04] p-3">
            <div className="text-center text-[11px] font-semibold uppercase tracking-[0.14em] text-emerald-300">Trusted Ledger (api)</div>
            <div className="grid grid-cols-3 gap-2">
              <Box icon={<Lock className={ic} />} title="Ingest" sub="verify signature, idempotent on bank id" tone="emerald" />
              <Box icon={<Copy className={ic} />} title="Dedup" sub="exact: blocked · fuzzy: quarantined" tone="emerald" />
              <Box icon={<Tags className={ic} />} title="Categorize" sub="user rule > static > Gemini" tone="emerald" />
            </div>
            <Box icon={<Repeat className={ic} />} title="Reconcile every 60 s" sub="pulls the bank list, diffs the ledger, recovers missing rows, logs the gap" tone="emerald" />
          </div>
          <div className="flex flex-col items-center text-[10px] uppercase tracking-wider text-slate-500"><Arrow /><span>store</span></div>
          <Box icon={<Database className={ic} />} title="Postgres 16" sub="ledger · rules · events · chats" tone="slate" />
        </div>

        <div className="my-4 flex items-center justify-center gap-3 text-[11px] uppercase tracking-wider text-slate-500"><ArrowD /> verified aggregates + data completeness score (complete / partial / stale)</div>

        {/* Row 2: AI */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-2xl border border-violet-400/25 bg-violet-400/[0.04] p-4">
            <div className="mb-3 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-violet-300"><Sparkles className="h-4 w-4" /> AI Insights · push (Genesis idea)</div>
            <div className="flex flex-wrap items-center gap-2">
              <Box title="Trust check" tone="violet" />
              <Arrow />
              <Box icon={<Cpu className={ic} />} title="Gemini" sub="only verified numbers" tone="violet" />
              <Arrow />
              <Box icon={<BadgeCheck className={ic} />} title="Fact-check" sub="every $ and %" tone="violet" />
            </div>
            <p className="mt-3 text-xs text-slate-400">Short cards, generated on a schedule. Fact-check fails twice → deterministic template, never a wrong number.</p>
          </div>
          <div className="rounded-2xl border border-sky-400/25 bg-sky-400/[0.04] p-4 shadow-[0_0_50px_-20px_rgba(56,189,248,0.6)]">
            <div className="mb-3 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-sky-300"><MessageSquare className="h-4 w-4" /> AI Finance Chat · pull (our feature)</div>
            <div className="flex flex-wrap items-center gap-2">
              <Box icon={<ShieldCheck className={ic} />} title="Guard: jev or Gemini" sub="jev if configured, else a Gemini classifier call" tone="rose" />
              <Arrow />
              <Box icon={<Database className={ic} />} title="Verified data" sub="intent + SQL aggregates + benchmarks" tone="sky" />
              <Arrow />
              <Box title="Data trust" sub="partial → caveat first" tone="amber" />
              <Arrow />
              <Box icon={<Cpu className={ic} />} title="Gemini" tone="sky" />
              <Arrow />
              <Box icon={<BadgeCheck className={ic} />} title="Fact-check" tone="emerald" />
            </div>
            <p className="mt-3 text-xs text-slate-400">Costs only when the user asks. Answers carry a Verified or Partial-data badge, plus tokens and $ per message.</p>
          </div>
        </div>

        <div className="my-4 flex items-center justify-center gap-3 text-[11px] uppercase tracking-wider text-slate-500"><ArrowD /> events (SSE) + answers</div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <Box icon={<Globe className={ic} />} title="React web app" sub="dashboard, transactions, insights, chat, test cases" tone="slate" />
          <Box icon={<Radio className={ic} />} title="Live Pipeline console" sub="every step streamed over SSE, same lines as docker logs" tone="emerald" />
          <Box icon={<BadgeCheck className={ic} />} title="Gemini key stays server-side" sub="the browser only talks to nginx → api" tone="slate" />
        </div>
      </Card>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="p-5">
          <h4 className="mb-2 font-semibold text-white">1 · Reliable data</h4>
          <p className="text-sm leading-relaxed text-slate-400">Exact duplicates are dropped, fuzzy duplicates are quarantined for review, missing transactions are pulled back within a minute, and corrections become rules that fix the merchant forever.</p>
        </Card>
        <Card className="p-5">
          <h4 className="mb-2 font-semibold text-white">2 · Trustworthy AI</h4>
          <p className="text-sm leading-relaxed text-slate-400">The model never sees raw rows and never does arithmetic. It phrases verified aggregates, then every number it wrote is matched back to SQL. If the data is partial, the answer says so first.</p>
        </Card>
        <Card className="p-5">
          <h4 className="mb-2 font-semibold text-white">3 · Retention</h4>
          <p className="text-sm leading-relaxed text-slate-400">Users who see wrong numbers cancel for "missing transactions". Correct numbers plus an assistant that admits what it does not know is how the ledger earns the right to coach.</p>
        </Card>
      </div>
    </div>
  );
}
