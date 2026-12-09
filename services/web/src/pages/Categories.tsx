import { useState } from 'react';
import { Link } from 'react-router-dom';
import { GraduationCap } from 'lucide-react';
import { api } from '../api';
import { useApp, useFetch } from '../state';
import { Badge, Card, EmptyState, ErrorNote, PageHeader, SectionTitle, Segmented, Skeleton } from '../components/ui';
import { catColor, pct, relTime, usd } from '../utils';

export default function Categories() {
  const { userId, dataVersion } = useApp();
  const [days, setDays] = useState(30);
  const cats = useFetch(() => api.categories(userId, days), [userId, days, dataVersion], userId + days);
  const bench = useFetch(() => api.byCategory(userId, days), [userId, days, dataVersion], userId + days);
  const rules = useFetch(() => api.rules(userId), [userId, dataVersion], userId);

  const max = Math.max(1, ...(cats.data?.categories ?? []).map((c) => c.amount_usd));
  const benchOf = (c: string) => bench.data?.by_category.find((b) => b.category === c);

  return (
    <div>
      <PageHeader
        title="Categories"
        subtitle="Spend per category and the rules the ledger learned from your corrections. One correction fixes the merchant forever."
        right={<Segmented value={days} onChange={setDays} options={[{ value: 14, label: '14 days' }, { value: 30, label: '30 days' }, { value: 90, label: '90 days' }]} />}
      />
      {cats.error && <ErrorNote error={cats.error} onRetry={cats.reload} />}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Card className="p-5 xl:col-span-8">
          <SectionTitle title="Spend per category" />
          {!cats.data ? (
            <div className="space-y-3">{Array.from({ length: 7 }).map((_, i) => <Skeleton key={i} className="h-14" />)}</div>
          ) : (
            <ul className="space-y-3">
              {cats.data.categories.map((c) => {
                const b = benchOf(c.category);
                return (
                  <li key={c.category} className="rounded-xl border border-white/[0.05] bg-white/[0.02] p-4 transition hover:border-white/15">
                    <div className="flex items-center gap-3">
                      <span className="h-3 w-3 rounded-full" style={{ background: catColor(c.category) }} />
                      <Link to={`/transactions?category=${c.category}`} className="font-semibold text-white hover:underline">{c.category}</Link>
                      <span className="text-xs text-slate-500">{c.txn_count} txns</span>
                      <span className="ml-auto text-lg font-bold tabular-nums text-white">{usd(c.amount_usd)}</span>
                      <span className="w-14 text-right text-sm tabular-nums text-slate-400">{pct(c.share_pct)}</span>
                    </div>
                    <div className="relative mt-3 h-2 overflow-hidden rounded-full bg-white/[0.06]">
                      <div className="h-full rounded-full transition-all duration-700" style={{ width: `${(c.amount_usd / max) * 100}%`, background: catColor(c.category) }} />
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
                      {b?.benchmark_share_pct != null && <span>Pocket median share: <b className="text-slate-300">{pct(b.benchmark_share_pct)}</b></span>}
                      {b && b.change_pct !== null && <span>vs previous period: <b className={b.change_pct > 0 ? 'text-rose-300' : 'text-emerald-300'}>{b.change_pct > 0 ? '+' : ''}{pct(b.change_pct)}</b></span>}
                    </div>
                    {c.rules.length > 0 && (
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        {c.rules.map((r) => (
                          <Badge key={r.id} tone="violet" icon={<GraduationCap className="h-3 w-3" />} title={r.description}>
                            {r.merchant} → {r.category}
                          </Badge>
                        ))}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <Card className="p-5 xl:col-span-4">
          <SectionTitle title="Learned rules" icon={<GraduationCap className="h-4 w-4" />} right={rules.data && <Badge tone="violet">{rules.data.rules.length}</Badge>} />
          {!rules.data ? (
            <Skeleton className="h-48" />
          ) : rules.data.rules.length === 0 ? (
            <EmptyState title="No rules yet" text="Change a category on the Transactions page and the app will learn a rule for that merchant." />
          ) : (
            <ul className="space-y-2">
              {rules.data.rules.map((r) => (
                <li key={r.id} className="rounded-xl border border-white/[0.06] bg-white/[0.03] px-3.5 py-3 animate-fade-up">
                  <div className="flex items-center gap-2 text-sm font-medium text-white">
                    {r.merchant}
                    <span className="text-slate-500">→</span>
                    <span style={{ color: catColor(r.category) }}>{r.category}</span>
                  </div>
                  <div className="mt-1 flex items-center gap-2 text-[11px] text-slate-500">
                    <Badge tone={r.origin === 'user_correction' ? 'emerald' : 'slate'}>{r.origin === 'user_correction' ? 'learned live' : 'from history'}</Badge>
                    <span>{r.hits} auto-fixes</span>
                    <span>· {relTime(r.created_at)}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
