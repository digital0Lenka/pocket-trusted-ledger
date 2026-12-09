import { useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Check, Copy, Plus, RotateCcw, Search, Trash2 } from 'lucide-react';
import { api, CATEGORIES, errorMessage, type Transaction } from '../api';
import { useApp, useFetch } from '../state';
import { Badge, Card, EmptyState, ErrorNote, Modal, PageHeader, Skeleton, Spinner } from '../components/ui';
import { catColor, cx, shortDate, usd } from '../utils';

function StatusChips({ t }: { t: Transaction }) {
  return (
    <div className="flex flex-wrap gap-1">
      {t.tags.map((tag) => {
        switch (tag) {
          case 'bank': return <Badge key={tag} tone="slate">bank</Badge>;
          case 'manual': return <Badge key={tag} tone="sky">manual</Badge>;
          case 'recovered':
            return (
              <Badge key={tag} tone="emerald" title="Arrived via reconciliation or was imported late" icon={<RotateCcw className="h-3 w-3" />}>
                recovered{t.gap_days ? ` · ${t.gap_days}d late` : t.recovered_lag_s ? ` · ${Math.round(t.recovered_lag_s)}s` : ''}
              </Badge>
            );
          case 'suspected_duplicate': return <Badge key={tag} tone="amber" icon={<Copy className="h-3 w-3" />}>suspected duplicate</Badge>;
          case 'duplicate_confirmed': return <Badge key={tag} tone="rose" icon={<Trash2 className="h-3 w-3" />}>duplicate · excluded</Badge>;
          case 'recategorized': return <Badge key={tag} tone="violet" title={`was ${t.original_category ?? '?'}`}>recategorized</Badge>;
          default: return <Badge key={tag}>{tag}</Badge>;
        }
      })}
      {t.webhook_hits > 1 && <Badge tone="amber" title="The bank delivered this id more than once; extra deliveries were blocked">x{t.webhook_hits} delivered · blocked</Badge>}
    </div>
  );
}

function AddModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const { userId, user, toast } = useApp();
  const [merchant, setMerchant] = useState('');
  const [amount, setAmount] = useState('');
  const [category, setCategory] = useState('');
  const [date, setDate] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const a = parseFloat(amount);
    if (!merchant.trim() || !(a > 0)) {
      toast({ tone: 'warn', title: 'Merchant and a positive amount are required' });
      return;
    }
    setBusy(true);
    try {
      const t = await api.addTransaction({ user_id: userId, merchant: merchant.trim(), amount_usd: a, category: category || null, event_date: date || null, note: note.trim() || null });
      toast({ tone: 'success', title: `Added ${t.merchant} ${usd(t.amount_usd)}`, text: `Categorized as ${t.category} (${t.category_source})` });
      setMerchant(''); setAmount(''); setCategory(''); setDate(''); setNote('');
      onDone();
      onClose();
    } catch (err) {
      toast({ tone: 'error', title: 'Could not add transaction', text: errorMessage(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="Add manual transaction">
      <form onSubmit={submit} className="space-y-3">
        <label className="block text-xs font-medium text-slate-400">Merchant
          <input className="input mt-1" value={merchant} onChange={(e) => setMerchant(e.target.value)} placeholder="e.g. Spotify" autoFocus />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block text-xs font-medium text-slate-400">Amount (USD)
            <input className="input mt-1" type="number" step="0.01" min="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="9.99" />
          </label>
          <label className="block text-xs font-medium text-slate-400">Date
            <input className="input mt-1" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            <span className="mt-1 block text-[10px] text-slate-600">empty = {user?.as_of ?? 'today'}</span>
          </label>
        </div>
        <label className="block text-xs font-medium text-slate-400">Category
          <select className="input mt-1" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">Auto-categorize</option>
            {CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        <label className="block text-xs font-medium text-slate-400">Note (optional)
          <input className="input mt-1" value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? <Spinner /> : <Plus className="h-4 w-4" />} Add transaction</button>
        </div>
      </form>
    </Modal>
  );
}

const PAGE = 50;

export default function Transactions() {
  const { userId, dataVersion, toast, bump, refreshCompleteness } = useApp();
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState('');
  const [category, setCategory] = useState(params.get('category') ?? '');
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);

  const list = useFetch(
    () => api.transactions({ user_id: userId, status, category, q, limit: PAGE, offset }),
    [userId, status, category, q, offset, dataVersion],
    userId + status + category + q + offset,
  );
  const data = list.data;

  const changeCategory = async (t: Transaction, cat: string) => {
    if (cat === t.category) return;
    setBusyId(t.id);
    try {
      const r = await api.setCategory(t.id, cat);
      if (r.rule_created && r.rule) {
        toast({
          tone: 'success',
          title: `Learned rule: ${r.rule.merchant} → ${r.rule.category}`,
          text: r.recategorized_count ? `${r.recategorized_count} other ${r.rule.merchant} transaction(s) re-categorized. Future ones will auto-correct.` : 'Future transactions from this merchant will be categorized automatically.',
        });
      } else {
        toast({ tone: 'info', title: `Category updated to ${cat}`, text: r.rule ? r.rule.description : undefined });
      }
      list.reload();
      bump();
    } catch (e) {
      toast({ tone: 'error', title: 'Could not change category', text: errorMessage(e) });
    } finally {
      setBusyId(null);
    }
  };

  const decide = async (t: Transaction, decision: 'confirm' | 'reject') => {
    setBusyId(t.id);
    try {
      await api.duplicateDecision(t.id, decision);
      toast(decision === 'confirm'
        ? { tone: 'success', title: 'Duplicate confirmed', text: `${t.merchant} ${usd(t.amount_usd)} stays excluded from your totals.` }
        : { tone: 'info', title: 'Marked as a real purchase', text: `${t.merchant} ${usd(t.amount_usd)} is now counted.` });
      list.reload();
      bump();
      refreshCompleteness();
    } catch (e) {
      toast({ tone: 'error', title: 'Could not save decision', text: errorMessage(e) });
    } finally {
      setBusyId(null);
    }
  };

  const reset = () => setOffset(0);

  return (
    <div>
      <PageHeader
        title="Transactions"
        subtitle="Every row carries its provenance: bank webhook, manual entry, recovered by reconciliation, quarantined as a suspected duplicate. Change a category once and the app learns the rule."
        right={<button className="btn btn-primary" onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Add manual transaction</button>}
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input className="input pl-9" placeholder="Search merchant or bank id" value={q} onChange={(e) => { setQ(e.target.value); reset(); }} />
        </div>
        <select className="input w-52" value={status} onChange={(e) => { setStatus(e.target.value); reset(); }}>
          <option value="">All statuses</option>
          <option value="active">Active (counted)</option>
          <option value="suspected_duplicate">Suspected duplicate</option>
          <option value="duplicate_confirmed">Duplicate confirmed</option>
        </select>
        <select className="input w-48" value={category} onChange={(e) => { setCategory(e.target.value); setParams(e.target.value ? { category: e.target.value } : {}); reset(); }}>
          <option value="">All categories</option>
          {CATEGORIES.map((c) => <option key={c}>{c}</option>)}
        </select>
        <div className="ml-auto text-sm text-slate-500">{data ? `${data.total} transactions` : ''}</div>
      </div>

      {list.error && <div className="mb-4"><ErrorNote error={list.error} onRetry={list.reload} /></div>}

      <Card className="overflow-hidden">
        <table className="w-full">
          <thead className="border-b border-white/[0.06] bg-white/[0.02]">
            <tr>
              <th className="th">Date</th>
              <th className="th">Merchant</th>
              <th className="th">Category</th>
              <th className="th">Provenance</th>
              <th className="th text-right">Amount</th>
              <th className="th w-44 text-right">Review</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/[0.04]">
            {!data && list.loading &&
              Array.from({ length: 8 }).map((_, i) => (
                <tr key={i}><td colSpan={6} className="px-4 py-2"><Skeleton className="h-8" /></td></tr>
              ))}
            {data?.items.map((t) => (
              <tr
                key={t.id}
                className={cx(
                  'transition hover:bg-white/[0.03]',
                  t.status === 'suspected_duplicate' && 'bg-amber-500/[0.06]',
                  t.status === 'duplicate_confirmed' && 'opacity-55',
                  t.recovered && 'shadow-[inset_2px_0_0_0_rgba(52,211,153,0.6)]',
                )}
              >
                <td className="td whitespace-nowrap text-slate-400">{shortDate(t.event_date)}</td>
                <td className="td">
                  <div className={cx('font-medium text-white', t.status === 'duplicate_confirmed' && 'line-through')}>{t.merchant}</div>
                  <div className="font-mono text-[11px] text-slate-600">{t.bank_txn_id ?? 'manual'}</div>
                </td>
                <td className="td">
                  <div className="relative inline-flex items-center">
                    <span className="pointer-events-none absolute left-2.5 h-2 w-2 rounded-full" style={{ background: catColor(t.category) }} />
                    <select
                      className="cursor-pointer appearance-none rounded-lg border border-white/10 bg-white/[0.04] py-1 pl-6 pr-6 text-sm text-slate-200 outline-none transition hover:border-white/25 focus:border-emerald-400/60 disabled:opacity-50"
                      value={t.category}
                      disabled={busyId === t.id || t.status !== 'active'}
                      title="Change category: the app learns a rule for this merchant"
                      onChange={(e) => changeCategory(t, e.target.value)}
                    >
                      {CATEGORIES.map((c) => <option key={c} value={c} className="bg-ink-850">{c}</option>)}
                    </select>
                  </div>
                </td>
                <td className="td"><StatusChips t={t} /></td>
                <td className="td whitespace-nowrap text-right font-semibold tabular-nums text-white">{usd(t.amount_usd)}</td>
                <td className="td text-right">
                  {t.status === 'suspected_duplicate' && (
                    <div className="inline-flex gap-1.5">
                      <button className="btn btn-sm btn-danger" disabled={busyId === t.id} onClick={() => decide(t, 'confirm')} title="Yes, it is a duplicate: keep it excluded">
                        <Trash2 className="h-3.5 w-3.5" /> Duplicate
                      </button>
                      <button className="btn btn-sm" disabled={busyId === t.id} onClick={() => decide(t, 'reject')} title="No, a real purchase: count it">
                        <Check className="h-3.5 w-3.5" /> Real
                      </button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && data.items.length === 0 && <EmptyState title="No transactions match" text="Try clearing the filters." />}
        {data && data.total > PAGE && (
          <div className="flex items-center justify-between border-t border-white/[0.06] px-4 py-3 text-sm text-slate-400">
            <span>{offset + 1}-{Math.min(offset + PAGE, data.total)} of {data.total}</span>
            <div className="flex gap-2">
              <button className="btn btn-sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</button>
              <button className="btn btn-sm" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</button>
            </div>
          </div>
        )}
      </Card>

      <AddModal open={adding} onClose={() => setAdding(false)} onDone={() => { list.reload(); bump(); refreshCompleteness(); }} />
    </div>
  );
}
