import { AlertTriangle, RefreshCw, ShieldCheck, Timer } from 'lucide-react';
import { useState } from 'react';
import { api, errorMessage, type Completeness } from '../api';
import { useApp } from '../state';
import { cx, toneClasses, trustTone } from '../utils';
import { Skeleton, Spinner } from './ui';

const STROKE: Record<string, string> = { emerald: '#34d399', amber: '#fbbf24', slate: '#94a3b8', rose: '#fb7185' };

export function Gauge({ score, status }: { score: number; status: string }) {
  const r = 70;
  const circ = Math.PI * r; // half circle
  const tone = trustTone(status);
  const color = STROKE[tone];
  const dash = (Math.max(0, Math.min(100, score)) / 100) * circ;
  return (
    <svg viewBox="0 0 180 104" className="mx-auto w-full max-w-[250px]">
      <defs>
        <linearGradient id="gaugeG" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor={color} stopOpacity="0.55" />
          <stop offset="100%" stopColor={color} />
        </linearGradient>
      </defs>
      <path d="M 20 90 A 70 70 0 0 1 160 90" fill="none" stroke="rgba(255,255,255,0.07)" strokeWidth="14" strokeLinecap="round" />
      <path
        d="M 20 90 A 70 70 0 0 1 160 90"
        fill="none"
        stroke="url(#gaugeG)"
        strokeWidth="14"
        strokeLinecap="round"
        strokeDasharray={`${dash} ${circ}`}
        style={{ transition: 'stroke-dasharray 0.8s ease, stroke 0.4s' }}
      />
      <text x="90" y="80" textAnchor="middle" className="fill-white" style={{ fontSize: 34, fontWeight: 700 }}>
        {score}
      </text>
      <text x="90" y="98" textAnchor="middle" className="fill-slate-500" style={{ fontSize: 9, letterSpacing: 2 }}>
        DATA TRUST
      </text>
    </svg>
  );
}

export function useReconcileNow() {
  const { toast, bump, refreshCompleteness, refreshReconcile } = useApp();
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      const r = await api.reconcile();
      toast({ tone: 'success', title: `Reconciled: +${r.recovered} recovered`, text: `${r.missing_found} missing found, ${r.suspected_duplicates} quarantined (${r.duration_ms ?? 0} ms)` });
      bump();
      refreshCompleteness();
      refreshReconcile();
    } catch (e) {
      toast({ tone: 'error', title: 'Reconcile failed', text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  };
  return { busy, run };
}

export function TrustMeter({ c, showAction = true }: { c: Completeness | null; showAction?: boolean }) {
  const { busy, run: reconcileNow } = useReconcileNow();

  if (!c) return <Skeleton className="h-52 w-full" />;
  const tone = trustTone(c.status);
  const t = toneClasses[tone];
  const Icon = c.status === 'complete' ? ShieldCheck : c.status === 'partial' ? AlertTriangle : Timer;
  return (
    <div>
      <Gauge score={c.score} status={c.status} />
      <div className={cx('mx-auto -mt-1 flex w-fit items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-wide', t.text, t.bg, t.border)}>
        <Icon className="h-3.5 w-3.5" />
        {c.status}
      </div>
      <div className="mt-4 space-y-2">
        {c.reasons.length === 0 ? (
          <p className="text-center text-xs text-slate-400">Bank and ledger agree: no sync gaps, no unreviewed duplicates.</p>
        ) : (
          c.reasons.map((r, i) => (
            <div key={i} className="flex gap-2 rounded-lg bg-amber-500/[0.07] px-3 py-2 text-xs text-amber-100/90">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" />
              {r.message}
            </div>
          ))
        )}
      </div>
      {c.bank_txn_count !== undefined && (
        <div className="mt-3 flex justify-between rounded-lg bg-white/[0.04] px-3 py-2 text-xs text-slate-400">
          <span>Bank: <b className="text-slate-200">{c.bank_txn_count}</b> txns</span>
          <span>Ledger: <b className="text-slate-200">{c.ledger_txn_count}</b> txns</span>
        </div>
      )}
      {showAction && c.status !== 'complete' && (
        <button className="btn btn-primary mt-3 w-full" onClick={reconcileNow} disabled={busy}>
          {busy ? <Spinner /> : <RefreshCw className="h-4 w-4" />} Reconcile now
        </button>
      )}
    </div>
  );
}
