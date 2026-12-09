import { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  AlertTriangle, BookOpen, CheckCircle2, ChevronDown, FlaskConical, Info, LayoutDashboard, MessageSquare, Radio, ShieldCheck,
  Sparkles, Tags, ArrowLeftRight, Timer, X, XCircle, WifiOff, Check,
} from 'lucide-react';
import { useApp, useNow } from '../state';
import { Badge, Dot } from './ui';
import { cx, toneClasses, trustTone } from '../utils';
import type { Completeness } from '../api';

// ---------------------------------------------------------------------------------------------- logo
export function Logo() {
  return (
    <div className="flex items-center gap-3 px-1">
      <div className="relative flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-300 to-teal-500 shadow-glow">
        <svg viewBox="0 0 32 32" className="h-6 w-6" fill="none" stroke="#05080f" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M9 24V9h7.5a4.75 4.75 0 010 9.5H12" />
        </svg>
      </div>
      <div className="leading-tight">
        <div className="text-[17px] font-bold tracking-tight text-white">
          Pocket <span className="text-slate-500">·</span> <span className="gradient-text">Trusted Ledger</span>
        </div>
        <div className="text-[11px] text-slate-500">reliable data → trustworthy AI</div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- trust pill
export function TrustPill({ c, compact }: { c: Completeness | null; compact?: boolean }) {
  if (!c) return <div className="skeleton h-8 w-40" />;
  const tone = trustTone(c.status);
  const t = toneClasses[tone];
  const label = c.status === 'complete' ? 'Data complete' : c.status === 'partial' ? 'Data partial' : 'Data stale';
  return (
    <div className="group relative">
      <div className={cx('flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm font-medium', t.text, t.bg, t.border)}>
        {c.status === 'complete' ? <ShieldCheck className="h-4 w-4" /> : c.status === 'partial' ? <AlertTriangle className="h-4 w-4" /> : <Timer className="h-4 w-4" />}
        {!compact && <span>{label}</span>}
        <span className="rounded-full bg-black/30 px-1.5 text-xs tabular-nums">{c.score}</span>
        <Dot tone={tone} pulse={c.status !== 'complete'} />
      </div>
      <div className="pointer-events-none absolute right-0 top-full z-40 mt-2 w-80 translate-y-1 rounded-xl border border-white/10 bg-ink-850/95 p-3 text-xs opacity-0 shadow-2xl backdrop-blur transition group-hover:translate-y-0 group-hover:opacity-100">
        <div className={cx('mb-1 font-semibold', t.text)}>Data Trust: {c.status} (score {c.score}/100)</div>
        {c.reasons.length === 0 ? (
          <div className="text-slate-400">Bank and ledger agree. No sync gaps, no unreviewed duplicates. AI answers are fully verified.</div>
        ) : (
          <ul className="space-y-1.5 text-slate-300">
            {c.reasons.map((r, i) => (
              <li key={i} className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-400" />
                {r.message}
              </li>
            ))}
          </ul>
        )}
        {c.bank_txn_count !== undefined && (
          <div className="mt-2 border-t border-white/10 pt-2 text-slate-500">
            bank {c.bank_txn_count} txns · ledger {c.ledger_txn_count}
          </div>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- countdown
export function useCountdown() {
  const { reconcile, refreshReconcile } = useApp();
  const now = useNow(500);
  const refetched = useRef<string | null>(null);
  const next = reconcile?.next_run_at ? new Date(reconcile.next_run_at).getTime() : null;
  const left = next !== null ? Math.max(0, Math.ceil((next - now) / 1000)) : null;
  useEffect(() => {
    if (next !== null && now >= next && refetched.current !== reconcile?.next_run_at) {
      refetched.current = reconcile?.next_run_at ?? null;
      setTimeout(refreshReconcile, 1200);
    }
  }, [now, next, reconcile?.next_run_at, refreshReconcile]);
  const interval = reconcile?.interval_seconds ?? 60;
  return { left, interval, enabled: reconcile?.auto_enabled ?? true, running: !!reconcile?.running, known: !!reconcile };
}

/** Calm top-bar chip: no per-second ticking (the live countdown lives on the Live Pipeline page). */
function CountdownChip() {
  const { reconcile } = useApp();
  if (!reconcile) return <div className="skeleton h-8 w-44" />;
  const enabled = reconcile.auto_enabled ?? true;
  const running = !!reconcile.running;
  return (
    <div className="flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1.5 text-sm text-slate-300" title="The ledger is compared with the bank automatically. Live countdown: Live Pipeline page.">
      <Timer className={cx('h-4 w-4', running ? 'animate-spin text-emerald-300' : 'text-slate-400')} />
      {running ? (
        <span className="text-emerald-300">Reconciling…</span>
      ) : enabled ? (
        <span>
          Auto-reconcile <span className="font-semibold text-white">every {reconcile.interval_seconds ?? 60}s</span>
        </span>
      ) : (
        <span className="text-amber-300">Auto-reconcile paused</span>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- user switcher
function UserSwitcher() {
  const { users, userId, setUserId, user, completenessAll } = useApp();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', h);
    return () => document.removeEventListener('mousedown', h);
  }, []);
  const short = (u: { user_id: string; label: string }) => `${u.user_id} · ${u.label}`;
  return (
    <div className="relative" ref={ref}>
      <div className="mb-1.5 px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Viewing as</div>
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between gap-2 rounded-xl border border-white/10 bg-white/[0.04] px-3 py-2.5 text-left text-sm transition hover:bg-white/[0.08]"
      >
        <div className="flex min-w-0 items-center gap-2">
          <Dot tone={trustTone(completenessAll[userId]?.status ?? 'complete')} />
          <span className="truncate font-medium text-white">{user ? short(user) : userId}</span>
        </div>
        <ChevronDown className={cx('h-4 w-4 shrink-0 text-slate-400 transition', open && 'rotate-180')} />
      </button>
      {user && <div className="mt-1.5 px-1 text-[11px] leading-snug text-slate-500">{user.country} · goal: {user.onboarding_goal} · today = {user.as_of}</div>}
      {open && (
        <div className="absolute left-0 right-0 top-[68px] z-50 max-h-[360px] overflow-auto rounded-xl border border-white/10 bg-ink-850 p-1.5 shadow-2xl animate-fade-up">
          {users.map((u) => {
            const c = completenessAll[u.user_id];
            return (
              <button
                key={u.user_id}
                onClick={() => { setUserId(u.user_id); setOpen(false); }}
                className={cx('flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-white/[0.07]', u.user_id === userId && 'bg-white/[0.06]')}
              >
                <span className="mt-1.5"><Dot tone={trustTone(c?.status ?? 'complete')} pulse={c && c.status !== 'complete'} /></span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-white">{short(u)}</span>
                  <span className="block truncate text-[11px] text-slate-500">{u.reason}</span>
                </span>
                {u.user_id === userId && <Check className="mt-0.5 h-4 w-4 text-emerald-400" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- sidebar
function NavItem({ to, icon, label, badge }: { to: string; icon: JSX.Element; label: string; badge?: string }) {
  return (
    <NavLink
      to={to}
      end={to === '/'}
      className={({ isActive }) =>
        cx(
          'group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition',
          isActive ? 'bg-emerald-400/10 text-emerald-200 shadow-[inset_0_0_0_1px_rgba(52,211,153,0.25)]' : 'text-slate-400 hover:bg-white/[0.05] hover:text-white',
        )
      }
    >
      {icon}
      <span className="flex-1">{label}</span>
      {badge && <span className="rounded-md bg-emerald-400/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-emerald-300">{badge}</span>}
    </NavLink>
  );
}

function Sidebar() {
  const { features } = useApp();
  const ic = 'h-[18px] w-[18px]';
  return (
    <aside className="flex w-[272px] shrink-0 flex-col gap-6 border-r border-white/[0.06] bg-ink-900/60 px-4 py-6 backdrop-blur-xl">
      <Logo />
      <UserSwitcher />
      <nav className="flex flex-1 flex-col gap-1">
        <NavItem to="/" icon={<LayoutDashboard className={ic} />} label="Dashboard" />
        <NavItem to="/transactions" icon={<ArrowLeftRight className={ic} />} label="Transactions" />
        <NavItem to="/categories" icon={<Tags className={ic} />} label="Categories" />
        {features?.insights && <NavItem to="/insights" icon={<Sparkles className={ic} />} label="AI Insights" />}
        {features?.chat && <NavItem to="/chat" icon={<MessageSquare className={ic} />} label="AI Chat" badge="new" />}
        <div className="my-2 h-px bg-white/[0.06]" />
        <NavItem to="/pipeline" icon={<Radio className={ic} />} label="Live Pipeline" />
        <NavItem to="/testcases" icon={<FlaskConical className={ic} />} label="Test Cases" />
        <NavItem to="/about" icon={<BookOpen className={ic} />} label="How it works" />
      </nav>
      <div className="rounded-xl border border-white/[0.07] bg-white/[0.03] p-3 text-[11px] leading-relaxed text-slate-500">
        <div className="mb-1 font-semibold text-slate-300">One shared Trusted Ledger</div>
        AI Insights (push) and AI Chat (pull) both speak only over verified aggregates, then pass a fact-check.
        {features && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            <Badge tone={features.insights ? 'emerald' : 'slate'}>Insights {features.insights ? 'on' : 'off'}</Badge>
            <Badge tone={features.chat ? 'emerald' : 'slate'}>Chat {features.chat ? 'on' : 'off'}</Badge>
            {features.gemini_model && <Badge tone="sky">{features.gemini_model}</Badge>}
          </div>
        )}
      </div>
    </aside>
  );
}

// ---------------------------------------------------------------------------------------------- top bar
function TopBar() {
  const { completeness, sseConnected, bootError } = useApp();
  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-4 border-b border-white/[0.06] bg-ink-950/70 px-8 py-3.5 backdrop-blur-xl">
      <div className="flex items-center gap-2 text-sm text-slate-400">
        {bootError ? (
          <Badge tone="rose" icon={<WifiOff className="h-3 w-3" />}>API unreachable, retrying…</Badge>
        ) : (
          <Badge tone={sseConnected ? 'emerald' : 'amber'} icon={<Dot tone={sseConnected ? 'emerald' : 'amber'} pulse />}>
            {sseConnected ? 'live stream connected' : 'connecting…'}
          </Badge>
        )}
      </div>
      <div className="flex items-center gap-3">
        <CountdownChip />
        <TrustPill c={completeness} />
      </div>
    </header>
  );
}

// ---------------------------------------------------------------------------------------------- toasts
function Toasts() {
  const { toasts, dismissToast } = useApp();
  return (
    <div className="pointer-events-none fixed bottom-6 right-6 z-[60] flex w-[380px] flex-col gap-2.5">
      {toasts.map((t) => {
        const tone = t.tone === 'success' ? 'emerald' : t.tone === 'error' ? 'rose' : t.tone === 'warn' ? 'amber' : 'sky';
        const c = toneClasses[tone];
        const Icon = t.tone === 'success' ? CheckCircle2 : t.tone === 'error' ? XCircle : t.tone === 'warn' ? AlertTriangle : Info;
        return (
          <div key={t.id} className={cx('pointer-events-auto flex animate-toast-in items-start gap-3 rounded-xl border bg-ink-850/95 p-3.5 shadow-2xl backdrop-blur', c.border)}>
            <Icon className={cx('mt-0.5 h-5 w-5 shrink-0', c.text)} />
            <div className="min-w-0 flex-1">
              <div className="text-sm font-semibold text-white">{t.title}</div>
              {t.text && <div className="mt-0.5 text-xs leading-relaxed text-slate-400">{t.text}</div>}
            </div>
            <button onClick={() => dismissToast(t.id)} className="text-slate-500 hover:text-white" aria-label="Dismiss">
              <X className="h-4 w-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}

export default function Layout() {
  return (
    <div className="flex h-full">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col overflow-y-auto">
        <TopBar />
        <main className="mx-auto w-full max-w-[1500px] flex-1 px-8 py-7">
          <Outlet />
        </main>
      </div>
      <Toasts />
    </div>
  );
}
