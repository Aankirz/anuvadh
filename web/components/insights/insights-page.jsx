'use client';

import { useCallback, useEffect, useState } from 'react';
import { ArrowRight, LoaderCircle, RotateCw } from 'lucide-react';
import { AppHeader } from '@/components/app-header';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { QaChecks, ScoreRing, TicketCard, formatDuration } from '@/components/desk/wrap-up';
import { request } from '@/lib/api';
import { cn } from '@/lib/utils';
import { saveSupportKey, savedSupportKey } from '@/lib/support-key';

const REFRESH_MS = 10000;
const OUTCOME_TONE = {
  resolved: 'bg-success', refund_requested: 'bg-info', escalated: 'bg-warning', follow_up: 'bg-destructive', no_conversation: 'bg-muted-foreground/40',
};
const OUTCOME_LABEL = {
  resolved: 'Resolved', refund_requested: 'Refund requested', escalated: 'Escalated', follow_up: 'Follow-up', no_conversation: 'No conversation',
};
const when = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

function useInsights(supportKey) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(async () => {
    try {
      const response = await fetch('/api/insights', { headers: supportKey ? { 'X-Support-Key': supportKey } : {}, cache: 'no-store' });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw Object.assign(new Error(body.detail || 'Insights could not load.'), { status: response.status });
      setData(body);
      setError(null);
    } catch (problem) {
      setError(problem);
    }
  }, [supportKey]);
  useEffect(() => {
    void load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);
  return { data, error, reload: load };
}

const NO_DATA = '—';

function seconds(value) {
  return value == null ? NO_DATA : formatDuration(value);
}

function Stat({ label, value, detail }) {
  return <div className="flex flex-col gap-1 bg-background px-5 py-4">
    <dt className="text-xs text-muted-foreground">{label}</dt>
    <dd className="font-mono text-2xl font-semibold tabular-nums tracking-tight">{value}</dd>
    {detail && <dd className="text-xs text-muted-foreground">{detail}</dd>}
  </div>;
}

function Bars({ items, tone = 'bg-foreground/80', empty }) {
  if (!items.length) return <p className="text-sm text-muted-foreground">{empty}</p>;
  const max = Math.max(...items.map(item => item.count));
  return <ul className="flex flex-col gap-3">
    {items.map(item => <li key={item.label} className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3 text-sm">
        <span>{item.label}</span>
        <span className="font-mono text-xs tabular-nums text-muted-foreground">{item.count} · {item.share}%</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
        <div className={cn('h-full origin-left rounded-full transition-transform duration-500 ease-out', tone)}
          style={{ transform: `scaleX(${item.count / max})` }} />
      </div>
    </li>)}
  </ul>;
}

function Panel({ title, detail, children, className }) {
  return <section className={cn('flex flex-col gap-4', className)}>
    <div>
      <h2 className="text-sm font-semibold">{title}</h2>
      {detail && <p className="text-sm text-muted-foreground">{detail}</p>}
    </div>
    {children}
  </section>;
}

function timing(spread) {
  return spread ? `${spread.median} s` : NO_DATA;
}

function usd(value) {
  return value == null ? NO_DATA : `$${value < 0.01 ? value.toFixed(4) : value.toFixed(3)}`;
}

/** Live speed measured on every phrase of real calls, and the Gemini audio cost they used. */
function SpeedAndCost({ performance }) {
  if (!performance) return null;
  const { phrase_saved: saved, voice_start: voice, cost } = performance;
  const rows = [
    ['Phrase saved after the speaker stops', timing(saved), saved && `slowest ${saved.slowest} s · ${saved.count} phrases`],
    ['Translated voice starts after the first word', timing(voice), voice && `slowest ${voice.slowest} s`],
    ['Gemini cost per call', usd(cost.per_call_usd), cost.calls ? `${cost.calls} measured ${cost.calls === 1 ? 'call' : 'calls'}` : 'No measured calls yet'],
    ['Gemini cost per call minute', usd(cost.per_minute_usd), 'Estimate at Gemini Live API audio prices'],
  ];
  return <dl className="flex flex-col divide-y rounded-xl border">
    {rows.map(([label, value, detail]) => <div key={label} className="flex items-baseline justify-between gap-4 px-4 py-3">
      <div>
        <dt className="text-sm">{label}</dt>
        {detail && <dd className="text-xs text-muted-foreground">{detail}</dd>}
      </div>
      <dd className="font-mono text-lg font-semibold tabular-nums">{value}</dd>
    </div>)}
  </dl>;
}

function OutcomeStrip({ outcomes }) {
  const total = outcomes.reduce((sum, item) => sum + item.count, 0);
  if (!total) return null;
  return <div className="flex flex-col gap-3">
    <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={outcomes.map(o => `${o.label} ${o.share}%`).join(', ')}>
      {outcomes.filter(item => item.count).map(item => <span key={item.key} className={OUTCOME_TONE[item.key]} style={{ flexGrow: item.count }} />)}
    </div>
    <ul className="flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-muted-foreground">
      {outcomes.map(item => <li key={item.key} className="flex items-center gap-1.5">
        <span className={cn('size-2 rounded-full', OUTCOME_TONE[item.key])} />{item.label} <span className="font-mono tabular-nums">{item.share}%</span>
      </li>)}
    </ul>
  </div>;
}

function CallsTable({ calls, selected, onSelect }) {
  return <div className="overflow-x-auto rounded-xl border">
    <table className="w-full min-w-[640px] text-sm">
      <thead className="border-b bg-muted/40 text-left text-xs text-muted-foreground">
        <tr><th className="px-4 py-2.5 font-medium">Customer</th><th className="px-4 py-2.5 font-medium">Reason for call</th>
          <th className="px-4 py-2.5 font-medium">Outcome</th><th className="px-4 py-2.5 text-right font-medium">Length</th>
          <th className="px-4 py-2.5 text-right font-medium">QA</th><th className="px-4 py-2.5 font-medium">Ended</th></tr>
      </thead>
      <tbody className="divide-y">
        {calls.map(call => <tr key={call.code} onClick={() => onSelect(call)}
          className={cn('cursor-pointer transition-colors hover:bg-accent/60', selected?.code === call.code && 'bg-accent')}>
          <td className="px-4 py-3">
            <button type="button" className="whitespace-nowrap text-left font-medium outline-none focus-visible:underline" onClick={() => onSelect(call)}>{call.customer?.name}</button>
          </td>
          <td className="px-4 py-3 text-muted-foreground">{call.intent_label}</td>
          <td className="px-4 py-3"><span className="flex items-center gap-1.5 whitespace-nowrap"><span className={cn('size-1.5 rounded-full', OUTCOME_TONE[call.outcome])} />{OUTCOME_LABEL[call.outcome]}
            {call.overridden && <span title="The rep changed the suggested outcome" className="rounded border px-1 text-[0.6875rem] text-muted-foreground">edited</span>}</span></td>
          <td className="px-4 py-3 text-right font-mono tabular-nums">{call.duration_seconds ? formatDuration(call.duration_seconds) : NO_DATA}</td>
          <td className="px-4 py-3 text-right font-mono tabular-nums">{call.qa.score}</td>
          <td className="whitespace-nowrap px-4 py-3 text-muted-foreground">{call.ended_at && when.format(new Date(call.ended_at))}</td>
        </tr>)}
      </tbody>
    </table>
  </div>;
}

function CallDetail({ call, onClose }) {
  return <aside aria-label={`Call with ${call.customer?.name}`} className="flex flex-col gap-6 rounded-xl border bg-surface p-5 animate-caption-in">
    <div className="flex items-start gap-3">
      <div>
        <h2 className="font-semibold">{call.customer?.name}</h2>
        <p className="text-sm text-muted-foreground">{call.intent_label} · {OUTCOME_LABEL[call.outcome]} · {formatDuration(call.duration_seconds)}</p>
      </div>
      <Button variant="ghost" size="sm" className="ml-auto" onClick={onClose}>Close</Button>
    </div>
    <p className="text-sm leading-relaxed">{call.summary}</p>
    {call.notes && <p className="text-sm text-muted-foreground">Rep notes: {call.notes}</p>}
    {call.ticket && <TicketCard ticket={call.ticket} />}
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-3"><ScoreRing score={call.qa.score} size={48} /><h3 className="text-sm font-semibold">Call quality</h3></div>
      <QaChecks qa={call.qa} />
    </div>
    {call.turns?.length > 0 && <details className="group">
      <summary className="cursor-pointer text-sm font-semibold">Transcript ({call.turns.length} turns)</summary>
      <ol className="mt-3 flex flex-col gap-2.5 text-sm">
        {call.turns.map((turn, index) => <li key={index} lang={turn.language}>
          <span className="font-medium">{turn.speaker === 'rep' ? 'Rep' : 'Customer'}: </span>{turn.text}
        </li>)}
      </ol>
    </details>}
  </aside>;
}

function KeyForm({ onSubmit, message }) {
  const [key, setKey] = useState('');
  return <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-6 px-4">
    <div className="flex flex-col gap-2">
      <h1 className="text-2xl font-semibold tracking-tight">Support insights</h1>
      <p className="text-sm text-muted-foreground">{message}</p>
    </div>
    <form className="flex flex-col gap-3" onSubmit={event => { event.preventDefault(); onSubmit(key); }}>
      <Label htmlFor="insights-key">Support access key</Label>
      <Input id="insights-key" type="password" required autoComplete="off" value={key} onChange={event => setKey(event.target.value)} />
      <Button>Open insights</Button>
    </form>
  </main>;
}

/** One sentence a manager can act on, built only from the saved calls. */
function headline({ totals, unresolved_reasons: reasons }) {
  const open = reasons.reduce((sum, item) => sum + item.count, 0);
  const calls = `${totals.calls} ${totals.calls === 1 ? 'call' : 'calls'}`;
  if (!open) return `All ${calls} were resolved on the call.`;
  return `${open} of ${calls} stayed open. Most common cause: ${reasons[0].label.toLowerCase()}.`;
}

function Dashboard({ data, onRefresh }) {
  const [selected, setSelected] = useState(null);
  const { totals } = data;
  if (!totals.calls) return <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center gap-3 px-4 text-center">
    <h1 className="text-2xl font-semibold tracking-tight">No saved calls yet</h1>
    <p className="text-muted-foreground">Wrap up a call on the support desk and it shows here: outcome, ticket, quality score and why it stayed open.</p>
    <Button asChild variant="outline" className="mx-auto mt-2"><a href="/support/">Open the support desk<ArrowRight /></a></Button>
  </main>;

  return <main className="mx-auto flex w-full max-w-[1280px] flex-col gap-10 px-4 py-8 sm:px-6">
    <div className="flex items-end gap-4">
      <div>
        <p className="text-sm text-muted-foreground">Support insights · updates every 10 seconds</p>
        <h1 className="mt-1 max-w-3xl text-2xl font-semibold tracking-tight text-balance sm:text-3xl">{headline(data)}</h1>
      </div>
      <Button variant="outline" size="sm" className="ml-auto" onClick={onRefresh}><RotateCw />Refresh</Button>
    </div>
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border sm:grid-cols-3 xl:grid-cols-6">
      <Stat label="Calls" value={totals.calls} detail={`${totals.open_tickets} ${totals.open_tickets === 1 ? 'ticket' : 'tickets'} raised`} />
      <Stat label="Resolved on the call" value={`${totals.resolved_share}%`} detail="Includes refunds requested" />
      <Stat label="Escalated" value={`${totals.escalated_share}%`} />
      <Stat label="Average handle time" value={seconds(totals.avg_handle_seconds)} />
      <Stat label="After-call work" value={seconds(totals.avg_wrapup_seconds)} detail="Hang-up to saved record" />
      <Stat label="Average quality score" value={totals.avg_qa_score} detail={`Reps changed ${totals.overridden_share}% of outcomes`} />
    </dl>
    <div className="grid gap-10 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
      <div className="flex flex-col gap-10">
        <Panel title="Why calls stay open" detail="Calls that ended without a resolution, by cause.">
          <Bars items={data.unresolved_reasons} tone="bg-destructive/80" empty="Every saved call was resolved." />
        </Panel>
        <Panel title="Recent calls" detail="Select a call to see its summary, ticket, quality checks and transcript.">
          <CallsTable calls={data.calls} selected={selected} onSelect={setSelected} />
        </Panel>
      </div>
      <div className="flex flex-col gap-10">
        {selected && <CallDetail call={selected} onClose={() => setSelected(null)} />}
        <Panel title="Outcomes"><OutcomeStrip outcomes={data.outcomes} /></Panel>
        <Panel title="Speed and cost" detail="Measured on live calls with voice captions.">
          <SpeedAndCost performance={data.performance} />
        </Panel>
        <Panel title="What customers call about"><Bars items={data.intents} empty="No reasons recorded." /></Panel>
        <Panel title="Coaching focus" detail="Quality checks reps miss most often.">
          <Bars items={data.coaching} tone="bg-warning" empty="No missed checks." />
        </Panel>
        <Panel title="Languages"><Bars items={data.languages} tone="bg-info" empty="No languages recorded." /></Panel>
      </div>
    </div>
  </main>;
}

export default function InsightsPage() {
  const [supportKey, setSupportKey] = useState(null);
  useEffect(() => setSupportKey(savedSupportKey()), []);
  const { data, error, reload } = useInsights(supportKey);

  function useKey(key) {
    saveSupportKey(key);
    setSupportKey(key);
  }

  return <div className="flex min-h-dvh flex-col">
    <AppHeader section="Insights" />
    {error?.status === 403 ? <KeyForm onSubmit={useKey} message={supportKey ? 'That key was not accepted. Try again.' : 'Enter the support access key to see call insights.'} />
      : error && !data ? <main className="mx-auto flex flex-1 flex-col items-center justify-center gap-3" role="alert">
        <p className="text-sm">{error.message}</p><Button variant="outline" onClick={reload}><RotateCw />Try again</Button></main>
        : !data ? <main className="mx-auto flex w-full max-w-[1280px] flex-col gap-6 px-6 py-8" aria-busy="true">
          <Skeleton className="h-8 w-56" /><Skeleton className="h-24 w-full" /><Skeleton className="h-64 w-full" /></main>
          : <Dashboard data={data} onRefresh={reload} />}
  </div>;
}
