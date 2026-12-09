import { useMemo, useState } from 'react';
import {
  Copy, EyeOff, FileWarning, KeyRound, Layers, PlugZap, Plus, RefreshCw, Search, Send, Tags, Terminal, Trash2, Zap,
} from 'lucide-react';
import { api, errorMessage, type ChaosAction, type PipelineEvent } from '../api';
import { useApp } from '../state';
import { useCountdown } from '../components/Layout';
import { Gauge } from '../components/TrustMeter';
import { Badge, Card, Dot, SectionTitle, Spinner, Toggle } from '../components/ui';
import { clock, cx, EVENT_GROUPS, eventTone, toneClasses, usd } from '../utils';

// ---------------------------------------------------------------------------------------------- chaos panel
function ChaosButton({ icon, title, desc, tone, busy, onClick, extra }: { icon: JSX.Element; title: string; desc: string; tone: string; busy: boolean; onClick: () => void; extra?: JSX.Element }) {
  return (
    <div className="flex items-stretch gap-2">
      <button
        onClick={onClick}
        disabled={busy}
        className="group flex flex-1 items-center gap-3 rounded-xl border border-white/[0.07] bg-white/[0.03] px-3.5 py-2.5 text-left transition hover:border-white/20 hover:bg-white/[0.07] active:scale-[0.99] disabled:opacity-50"
      >
        <span className={cx('flex h-9 w-9 shrink-0 items-center justify-center rounded-lg', tone)}>{busy ? <Spinner /> : icon}</span>
        <span className="min-w-0">
          <span className="block text-sm font-semibold text-white">{title}</span>
          <span className="block truncate text-[11px] text-slate-500">{desc}</span>
        </span>
      </button>
      {extra}
    </div>
  );
}

function CountdownRing() {
  const { left, interval, enabled, running, known } = useCountdown();
  const r = 34;
  const c = 2 * Math.PI * r;
  const frac = enabled && left !== null ? 1 - left / interval : 0;
  return (
    <div className="relative h-[92px] w-[92px] shrink-0">
      <svg viewBox="0 0 80 80" className="h-full w-full -rotate-90">
        <circle cx="40" cy="40" r={r} fill="none" stroke="rgba(255,255,255,0.07)" strokeWidth="6" />
        <circle
          cx="40" cy="40" r={r} fill="none" strokeWidth="6" strokeLinecap="round"
          stroke={enabled ? '#34d399' : '#fbbf24'}
          strokeDasharray={`${c * frac} ${c}`}
          style={{ transition: 'stroke-dasharray 0.5s linear' }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        {!known ? <Spinner /> : running ? <RefreshCw className="h-5 w-5 animate-spin text-emerald-300" /> : enabled ? (
          <>
            <span className="text-2xl font-bold tabular-nums text-white">{left ?? '-'}</span>
            <span className="-mt-0.5 text-[9px] uppercase tracking-wider text-slate-500">seconds</span>
          </>
        ) : (
          <span className="text-[10px] font-semibold uppercase tracking-wider text-amber-300">paused</span>
        )}
      </div>
    </div>
  );
}

function ChaosPanel() {
  const { userId, toast, reconcile, refreshReconcile, refreshCompleteness, completeness, bump } = useApp();
  const [busy, setBusy] = useState<string | null>(null);
  const [dupMode, setDupMode] = useState<'exact' | 'fuzzy'>('exact');
  const [dropCount, setDropCount] = useState(2);
  const [confirmReset, setConfirmReset] = useState(false);

  const chaos = async (key: string, action: ChaosAction, body: Record<string, any>, title: string) => {
    setBusy(key);
    try {
      const r = await api.chaos(action, { user_id: userId, ...body });
      const result = r.delivery?.response?.result as string | undefined;
      const tone = result === 'duplicate_blocked' || result === 'suspected_duplicate' ? 'warn' : action === 'drop-webhook' || action === 'bad-signature' ? 'warn' : 'success';
      toast({ tone, title: result ? `${title}: ${result.replace(/_/g, ' ')}` : title, text: r.note });
      refreshCompleteness();
      setTimeout(refreshCompleteness, 1500);
    } catch (e) {
      toast({ tone: 'error', title: `${title} failed`, text: errorMessage(e) });
    } finally {
      setBusy(null);
    }
  };

  const reconcileNow = async () => {
    setBusy('reconcile');
    try {
      const run = await api.reconcile();
      toast({ tone: run.recovered ? 'success' : 'info', title: `Reconciliation: +${run.recovered} recovered`, text: `${run.missing_found} missing found · ${run.suspected_duplicates} quarantined · ${run.duration_ms ?? 0} ms` });
      bump(); refreshCompleteness(); refreshReconcile();
    } catch (e) {
      toast({ tone: 'error', title: 'Reconcile failed', text: errorMessage(e) });
    } finally {
      setBusy(null);
    }
  };

  const toggleAuto = async (enabled: boolean) => {
    try {
      await api.reconcileAuto(enabled);
      refreshReconcile();
      toast({ tone: 'info', title: enabled ? 'Auto-reconcile resumed' : 'Auto-reconcile paused', text: enabled ? undefined : 'A sync gap will stay visible until you reconcile manually.' });
    } catch (e) {
      toast({ tone: 'error', title: 'Could not change auto-reconcile', text: errorMessage(e) });
    }
  };

  const doReset = async () => {
    if (!confirmReset) { setConfirmReset(true); setTimeout(() => setConfirmReset(false), 4000); return; }
    setBusy('reset');
    try {
      const r = await api.demoReset();
      toast({ tone: 'success', title: 'Demo reset', text: `${r.users} users, ${r.transactions} transactions reseeded.` });
      bump(); refreshCompleteness(); refreshReconcile();
    } catch (e) {
      toast({ tone: 'error', title: 'Reset failed', text: errorMessage(e) });
    } finally {
      setBusy(null);
      setConfirmReset(false);
    }
  };

  const small = 'rounded-lg border border-white/10 bg-ink-900 px-2 text-xs font-medium text-slate-300 outline-none';
  return (
    <div className="space-y-4">
      <Card className="p-5">
        <SectionTitle title="Auto-reconcile" icon={<RefreshCw className="h-4 w-4" />} />
        <div className="flex items-center gap-4">
          <CountdownRing />
          <div className="min-w-0 flex-1">
            <div className="text-sm text-slate-300">Ledger vs bank diff every <b className="text-white">{reconcile?.interval_seconds ?? 60}s</b></div>
            {reconcile?.last_run && (
              <div className="mt-1 text-[11px] text-slate-500">last run: {reconcile.last_run.trigger} · +{reconcile.last_run.recovered} recovered · {reconcile.last_run.duration_ms ?? 0} ms</div>
            )}
            <label className="mt-3 flex items-center gap-2 text-xs text-slate-400">
              <Toggle checked={reconcile?.auto_enabled ?? true} onChange={toggleAuto} disabled={!reconcile} />
              {reconcile?.auto_enabled === false ? 'Paused (keeps a gap visible)' : 'Running'}
            </label>
          </div>
        </div>
        <button className="btn btn-primary mt-4 w-full" onClick={reconcileNow} disabled={busy === 'reconcile'}>
          {busy === 'reconcile' ? <Spinner /> : <RefreshCw className="h-4 w-4" />} Run reconciliation now
        </button>
      </Card>

      <Card className="p-5">
        <SectionTitle title="Bank Chaos Panel" icon={<Zap className="h-4 w-4" />} right={<Badge tone="slate">as {userId}</Badge>} />
        <div className="space-y-2">
          <ChaosButton busy={busy === 'normal'} icon={<Plus className="h-4 w-4" />} tone="bg-emerald-500/15 text-emerald-300" title="Send normal transaction" desc="signed webhook, happy path" onClick={() => chaos('normal', 'send-normal', {}, 'Normal transaction')} />
          <ChaosButton
            busy={busy === 'dup'} icon={<Copy className="h-4 w-4" />} tone="bg-amber-500/15 text-amber-300" title="Send duplicate" desc={dupMode === 'exact' ? 'same bank id again, blocked' : 'new id, same amount/merchant, quarantined'}
            onClick={() => chaos('dup', 'send-duplicate', { mode: dupMode }, 'Duplicate')}
            extra={<select className={small} value={dupMode} onChange={(e) => setDupMode(e.target.value as 'exact' | 'fuzzy')}><option value="exact">exact</option><option value="fuzzy">fuzzy</option></select>}
          />
          <ChaosButton
            busy={busy === 'drop'} icon={<PlugZap className="h-4 w-4" />} tone="bg-rose-500/15 text-rose-300" title="Drop webhook (sync gap)" desc="booked at the bank, never delivered"
            onClick={() => chaos('drop', 'drop-webhook', { count: dropCount }, 'Webhook dropped')}
            extra={<select className={small} value={dropCount} onChange={(e) => setDropCount(Number(e.target.value))}>{[1, 2, 3, 5].map((n) => <option key={n} value={n}>x{n}</option>)}</select>}
          />
          <ChaosButton busy={busy === 'wrong'} icon={<Tags className="h-4 w-4" />} tone="bg-violet-500/15 text-violet-300" title="Wrong category" desc="bank labels Allegro as Groceries" onClick={() => chaos('wrong', 'wrong-category', {}, 'Wrong category')} />
          <ChaosButton busy={busy === 'burst'} icon={<Layers className="h-4 w-4" />} tone="bg-sky-500/15 text-sky-300" title="Burst" desc="5 txns + 1 exact duplicate" onClick={() => chaos('burst', 'burst', { count: 5, with_duplicate: true }, 'Burst')} />
          <ChaosButton busy={busy === 'sig'} icon={<KeyRound className="h-4 w-4" />} tone="bg-rose-500/15 text-rose-300" title="Forged signature" desc="HMAC fails, api answers 401" onClick={() => chaos('sig', 'bad-signature', {}, 'Forged webhook')} />
        </div>
        <button className={cx('btn mt-4 w-full', confirmReset && 'btn-danger')} onClick={doReset} disabled={busy === 'reset'}>
          {busy === 'reset' ? <Spinner /> : <Trash2 className="h-4 w-4" />} {confirmReset ? 'Click again to wipe & reseed all demo data' : 'Reset demo data'}
        </button>
      </Card>

      <Card className="p-4">
        <div className="flex items-center gap-4">
          <div className="w-28 shrink-0"><Gauge score={completeness?.score ?? 0} status={completeness?.status ?? 'stale'} /></div>
          <div className="min-w-0 text-xs text-slate-400">
            <div className="text-sm font-semibold capitalize text-white">{completeness?.status ?? '...'}</div>
            {completeness?.reasons[0]?.message ?? 'Bank and ledger agree.'}
          </div>
        </div>
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- console
const KEY_EVENTS = new Set(['DUPLICATE_BLOCKED', 'GAP_DETECTED', 'RECONCILED', 'GUARD_BLOCKED', 'SUSPECTED_DUPLICATE', 'RULE_LEARNED', 'FACTCHECK_PASSED', 'SIGNATURE_INVALID']);

function EventRow({ e, showUser }: { e: PipelineEvent; showUser: boolean }) {
  const [open, setOpen] = useState(false);
  const tone = eventTone(e);
  const t = toneClasses[tone];
  const d = e.data || {};
  const chips: string[] = [];
  if (d.ms != null) chips.push(`${d.ms} ms`);
  if (d.tokens_in != null) chips.push(`${d.tokens_in} in / ${d.tokens_out} out`);
  if (d.cost_usd != null) chips.push(`$${Number(d.cost_usd).toFixed(5)}`);
  return (
    <div className={cx('event-row border-b border-white/[0.04] px-3 py-1.5 font-mono text-[12.5px] transition hover:bg-white/[0.03]', KEY_EVENTS.has(e.type) && `${t.bg} shadow-[inset_3px_0_0_0] ${tone === 'rose' ? 'shadow-rose-400' : tone === 'amber' ? 'shadow-amber-400' : 'shadow-emerald-400'}`, e.level === 'debug' && 'opacity-50')}>
      <div className="flex cursor-pointer items-start gap-2.5" onClick={() => setOpen((o) => !o)}>
        <span className="w-[92px] shrink-0 pt-px text-slate-600">{clock(e.ts)}</span>
        <span className="w-5 shrink-0 text-center text-[15px] leading-5">{e.emoji}</span>
        <span className={cx('w-[178px] shrink-0 truncate pt-px font-semibold', t.text)}>{e.type}</span>
        {showUser && <span className="shrink-0 rounded bg-white/[0.06] px-1.5 text-[11px] leading-5 text-slate-400">{e.user_id ?? 'global'}</span>}
        <span className="min-w-0 flex-1 break-words text-slate-300">{e.message}</span>
        {chips.map((c, i) => <span key={i} className="shrink-0 rounded bg-white/[0.06] px-1.5 text-[11px] leading-5 text-slate-400">{c}</span>)}
        <span className="w-[8px]"><Dot tone={tone} /></span>
      </div>
      {open && <pre className="mt-1.5 overflow-auto rounded-lg bg-black/40 p-2.5 text-[11px] text-slate-400">{JSON.stringify({ id: e.id, level: e.level, user_id: e.user_id, data: e.data }, null, 2)}</pre>}
    </div>
  );
}

function Console() {
  const { events, sseConnected, userId, clearEvents } = useApp();
  const [scope, setScope] = useState<'user' | 'all'>('user');
  const [levels, setLevels] = useState<Record<string, boolean>>({ info: true, warn: true, error: true, debug: false });
  const [groups, setGroups] = useState<string[]>([]); // empty = all
  const [q, setQ] = useState('');

  const typeToGroup = useMemo(() => {
    const m: Record<string, string> = {};
    Object.entries(EVENT_GROUPS).forEach(([g, ts]) => ts.forEach((t) => (m[t] = g)));
    return m;
  }, []);

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return events
      .filter((e) => (scope === 'all' ? true : e.user_id === null || e.user_id === userId))
      .filter((e) => levels[e.level] !== false)
      .filter((e) => (groups.length === 0 ? true : groups.includes(typeToGroup[e.type] ?? 'System')))
      .filter((e) => (needle ? `${e.type} ${e.message} ${e.user_id ?? ''}`.toLowerCase().includes(needle) : true))
      .slice(0, 250);
  }, [events, scope, userId, levels, groups, q, typeToGroup]);

  const toggleGroup = (g: string) => setGroups((p) => (p.includes(g) ? p.filter((x) => x !== g) : [...p, g]));
  const lvlTone: Record<string, string> = { info: 'border-sky-400/40 text-sky-200', warn: 'border-amber-400/40 text-amber-200', error: 'border-rose-400/40 text-rose-200', debug: 'border-slate-400/30 text-slate-300' };

  return (
    <Card className="flex h-[calc(100vh-150px)] min-h-[560px] flex-col overflow-hidden !bg-ink-900/80">
      <div className="space-y-2.5 border-b border-white/[0.06] px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-white"><Terminal className="h-4 w-4 text-emerald-300" /> Live event console</div>
          <Badge tone={sseConnected ? 'emerald' : 'amber'} icon={<Dot tone={sseConnected ? 'emerald' : 'amber'} pulse />}>{sseConnected ? 'SSE live' : 'reconnecting'}</Badge>
          <span className="text-xs text-slate-500">{shown.length} shown / {events.length} buffered</span>
          <div className="ml-auto flex items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
              <input className="input !w-48 !py-1.5 pl-8 text-xs" placeholder="filter text…" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <button className="btn btn-sm" onClick={clearEvents}><Trash2 className="h-3.5 w-3.5" /> Clear</button>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button onClick={() => setScope(scope === 'user' ? 'all' : 'user')} className="chip border-white/15 bg-white/[0.05] text-slate-200 hover:bg-white/10">{scope === 'user' ? `${userId} + global` : 'all users'}</button>
          <span className="mx-1 h-4 w-px bg-white/10" />
          {(['info', 'warn', 'error', 'debug'] as const).map((l) => (
            <button key={l} onClick={() => setLevels({ ...levels, [l]: !levels[l] })} className={cx('chip transition', levels[l] ? lvlTone[l] + ' bg-white/[0.06]' : 'border-white/10 text-slate-600 line-through')}>
              {l === 'debug' && <EyeOff className="h-3 w-3" />}{l}
            </button>
          ))}
          <span className="mx-1 h-4 w-px bg-white/10" />
          {Object.keys(EVENT_GROUPS).map((g) => (
            <button key={g} onClick={() => toggleGroup(g)} className={cx('chip transition', groups.includes(g) ? 'border-emerald-400/50 bg-emerald-400/10 text-emerald-200' : 'border-white/10 text-slate-400 hover:text-slate-200')}>{g}</button>
          ))}
        </div>
      </div>
      <div className="flex-1 overflow-y-auto">
        {shown.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 text-center text-sm text-slate-500">
            <FileWarning className="h-8 w-8" />
            Nothing here yet. Press a button in the Bank Chaos Panel.
          </div>
        ) : (
          shown.map((e) => <EventRow key={e.id} e={e} showUser={scope === 'all'} />)
        )}
      </div>
    </Card>
  );
}

export default function Pipeline() {
  return (
    <div>
      <div className="mb-5 flex items-end justify-between">
        <div>
          <h1 className="text-[26px] font-bold tracking-tight text-white">Live Pipeline</h1>
          <p className="mt-1 text-sm text-slate-400">Break the bank on the left, watch the ledger defend itself on the right. Same lines as <code className="rounded bg-white/10 px-1.5 py-0.5 text-xs">docker compose logs -f api</code>.</p>
        </div>
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[400px_minmax(0,1fr)]">
        <ChaosPanel />
        <div className="xl:sticky xl:top-[84px] xl:self-start"><Console /></div>
      </div>
    </div>
  );
}
