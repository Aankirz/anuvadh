'use client';

import { useCallback, useEffect, useState } from 'react';
import { ChevronRight, LoaderCircle, Plus, RotateCw } from 'lucide-react';
import { AppHeader } from '@/components/app-header';
import { EnterpriseSwitch } from '@/components/enterprise-switch';
import { KeyForm } from '@/components/key-form';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { cn } from '@/lib/utils';
import { isInsurance, useEnterprises } from '@/lib/enterprise';
import { saveSupportKey, savedSupportKey } from '@/lib/support-key';

// Order statuses move with the clock in the CRM, so the page follows them.
const REFRESH_MS = 10000;
const SCENARIOS = [
  ['new_order', 'Just placed'],
  ['on_the_way', 'Out for delivery'],
  ['delivered_missing', 'Marked delivered, not received'],
  ['late', 'Late, never arrives'],
];
const STATUS_TONE = {
  Delivered: 'bg-success', 'Out for delivery': 'bg-info', 'Marked delivered': 'bg-warning',
  'Partly paid': 'bg-warning', Rejected: 'bg-destructive', 'Query pending': 'bg-info', Paid: 'bg-success',
  approved: 'bg-success', pending_review: 'bg-warning', open: 'bg-info',
};
const when = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
const rupees = amount => `₹${amount.toLocaleString('en-IN')}`;
const label = status => status.replace('_', ' ');

async function crmRequest(path, supportKey, options = {}) {
  const response = await fetch(path, {
    ...options, cache: 'no-store',
    headers: { 'Content-Type': 'application/json', ...(supportKey ? { 'X-Support-Key': supportKey } : {}) },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(body.detail || 'The CRM could not load.'), { status: response.status });
  return body;
}

function useCrm(supportKey, enterpriseId) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(async () => {
    if (supportKey === null || !enterpriseId) return;
    try {
      setData(await crmRequest('/api/crm?enterprise=' + encodeURIComponent(enterpriseId), supportKey));
      setError(null);
    } catch (problem) {
      setError(problem);
    }
  }, [supportKey, enterpriseId]);
  useEffect(() => {
    setData(null);
    void load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);
  return { data, error, reload: load };
}

function Status({ value }) {
  return <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
    <span className={cn('size-1.5 rounded-full', STATUS_TONE[value] ?? 'bg-muted-foreground/50')} />{label(value)}
  </span>;
}

function Table({ title, empty, columns, rows }) {
  return <section className="flex flex-col gap-2">
    <h3 className="text-xs font-medium text-muted-foreground">{title}</h3>
    {rows.length ? <div className="overflow-x-auto rounded-lg border">
      <table className="w-full min-w-[520px] text-sm">
        <tbody className="divide-y">
          {rows.map(row => <tr key={row.key}>{row.cells.map((cell, index) =>
            <td key={index} className={cn('whitespace-nowrap px-3 py-2', columns[index])}>{cell}</td>)}</tr>)}
        </tbody>
      </table>
    </div> : <p className="text-sm text-muted-foreground">{empty}</p>}
  </section>;
}

const OUTCOME = {
  resolved: 'Resolved', refund_requested: 'Refund requested', escalated: 'Escalated', follow_up: 'Follow-up',
  no_conversation: 'No conversation',
};
const SPEAKER = { customer: 'Customer', rep: 'Rep' };

/** A list whose rows open inline to show their details. Open rows stay open through the 10 s refresh. */
function Expandable({ title, empty, items, summary, detail }) {
  const [open, setOpen] = useState(() => new Set());
  const toggle = key => setOpen(current => {
    const next = new Set(current);
    if (!next.delete(key)) next.add(key);
    return next;
  });
  return <section className="flex flex-col gap-2">
    <h3 className="text-xs font-medium text-muted-foreground">{title}</h3>
    {items.length ? <ul className="divide-y overflow-hidden rounded-lg border">
      {items.map(item => {
        const expanded = open.has(item.key);
        return <li key={item.key}>
          <button type="button" aria-expanded={expanded} onClick={() => toggle(item.key)}
            className="flex w-full items-center gap-3 px-3 py-2 text-left text-sm outline-none transition-colors hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset">
            <ChevronRight aria-hidden="true" className={cn('size-4 shrink-0 text-muted-foreground transition-transform', expanded && 'rotate-90')} />
            {summary(item.value)}
          </button>
          {expanded && <div className="border-t bg-muted/30 px-3 py-3 sm:px-10">{detail(item.value)}</div>}
        </li>;
      })}
    </ul> : <p className="text-sm text-muted-foreground">{empty}</p>}
  </section>;
}

function LiveDot({ live }) {
  return <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
    <span className={cn('size-1.5 rounded-full', live ? 'animate-pulse bg-destructive' : 'bg-muted-foreground/50')} />
    {live ? 'Live' : 'Ended'}
  </span>;
}

function Conversation({ turns }) {
  if (!turns.length) return <p className="text-sm text-muted-foreground">Nothing said yet.</p>;
  return <ol className="flex flex-col gap-2.5">
    {turns.map((turn, index) => <li key={index} className="text-sm">
      <p className="text-xs text-muted-foreground">{SPEAKER[turn.speaker]} · {turn.language} · {when.format(new Date(turn.at))}</p>
      <p lang={turn.language}>{turn.text}</p>
      {turn.translation && <p className="text-muted-foreground">{turn.translation}</p>}
    </li>)}
  </ol>;
}

function Facts({ rows }) {
  return <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
    {rows.map(([term, value]) => <div key={term} className="contents">
      <dt className="text-muted-foreground">{term}</dt><dd className="min-w-0 break-words">{value}</dd>
    </div>)}
  </dl>;
}

function CallSummary({ call }) {
  const last = call.turns.at(-1);
  return <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-0.5">
    <LiveDot live={call.status === 'live'} />
    <span className="whitespace-nowrap text-muted-foreground">{when.format(new Date(call.started_at))}</span>
    <span className="whitespace-nowrap">{call.languages.join(' ⇄ ')}</span>
    {call.outcome && <span className="whitespace-nowrap">{OUTCOME[call.outcome] ?? label(call.outcome)}</span>}
    {call.ticket_id && <span className="whitespace-nowrap font-mono text-xs">{call.ticket_id}</span>}
    {last && <span className="min-w-0 basis-full truncate text-muted-foreground">{last.translation || last.text}</span>}
  </span>;
}

function CallDetail({ call }) {
  return <div className="flex flex-col gap-3">
    <p className="font-mono text-xs text-muted-foreground">Call {call.code} · {call.turns.length} lines</p>
    <Conversation turns={call.turns} />
  </div>;
}

function TicketSummary({ ticket }) {
  return <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-0.5">
    <span className="whitespace-nowrap font-mono text-xs">{ticket.id}</span>
    <span className="min-w-0 truncate">{ticket.title}</span>
    <span className="whitespace-nowrap text-muted-foreground">{ticket.team} · {ticket.priority}</span>
    <span className="ml-auto"><Status value={ticket.status} /></span>
  </span>;
}

function TicketDetail({ ticket, customer, orders, calls }) {
  const call = ticket.call_code && calls.find(item => item.code === ticket.call_code);
  const linked = ticket.orders.map(id => orders.find(order => order.id === id) ?? { id });
  return <div className="grid gap-5 lg:grid-cols-2">
    <div className="flex flex-col gap-4">
      <section className="flex flex-col gap-1.5">
        <h4 className="text-xs font-medium text-muted-foreground">Customer</h4>
        <Facts rows={[['Name', customer.name], ['ID', <span key="id" className="font-mono">{customer.id}</span>],
          ['City', customer.city], ['Tier', customer.tier], ['Language', customer.language]]} />
      </section>
      <section className="flex flex-col gap-1.5">
        <h4 className="text-xs font-medium text-muted-foreground">Ticket</h4>
        <Facts rows={[['Team', ticket.team], ['Priority', ticket.priority], ['SLA', `${ticket.sla_hours} hours`],
          ['Status', <Status key="s" value={ticket.status} />], ['Created', when.format(new Date(ticket.created_at))]]} />
      </section>
      {linked.length > 0 && <section className="flex flex-col gap-1.5">
        <h4 className="text-xs font-medium text-muted-foreground">Orders</h4>
        <ul className="flex flex-col gap-1 text-sm">{linked.map(order => <li key={order.id} className="flex flex-wrap gap-x-3">
          <span className="font-mono">{order.id}</span>
          {order.item && <span>{order.item}</span>}
          {order.amount_inr != null && <span className="font-mono tabular-nums">{rupees(order.amount_inr)}</span>}
          {order.status && <Status value={order.status} />}
        </li>)}</ul>
      </section>}
    </div>
    <div className="flex flex-col gap-4">
      <section className="flex flex-col gap-1.5">
        <h4 className="text-xs font-medium text-muted-foreground">The query</h4>
        <p className="whitespace-pre-line text-sm">{ticket.summary || 'No summary.'}</p>
      </section>
      {call && <section className="flex flex-col gap-1.5">
        <h4 className="text-xs font-medium text-muted-foreground">Call {call.code}</h4>
        <Conversation turns={call.turns} />
      </section>}
    </div>
  </div>;
}

function NewOrder({ customerId, onCreate }) {
  const [scenario, setScenario] = useState(SCENARIOS[0][0]);
  const [state, setState] = useState({ busy: false, error: '' });
  async function create() {
    setState({ busy: true, error: '' });
    try {
      await onCreate(customerId, scenario);
      setState({ busy: false, error: '' });
    } catch (problem) {
      setState({ busy: false, error: problem.message });
    }
  }
  return <div className="flex flex-wrap items-center gap-2">
    <Select value={scenario} onValueChange={setScenario}>
      <SelectTrigger aria-label="Order situation" className="h-8 w-[15rem] text-xs"><SelectValue /></SelectTrigger>
      <SelectContent>{SCENARIOS.map(([value, text]) => <SelectItem key={value} value={value}>{text}</SelectItem>)}</SelectContent>
    </Select>
    <Button size="sm" variant="outline" onClick={create} disabled={state.busy}>
      {state.busy ? <LoaderCircle className="animate-spin" /> : <Plus />}New demo order
    </Button>
    {state.error && <span role="alert" className="text-xs text-destructive">{state.error}</span>}
  </div>;
}

/** An insurance claim row: billed, paid and the decision. */
function claimCells(claim) {
  return [claim.id, claim.item, rupees(claim.amount_inr), rupees(claim.claim.paid_inr), <Status key="s" value={claim.status} />];
}

function Account({ account, onCreate, enterprise }) {
  const { customer, orders, refunds, tickets, calls = [] } = account;
  const insurance = isInsurance(enterprise);
  return <article className="flex flex-col gap-5 border-t pt-6">
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 className="font-semibold">{customer.name} <span className="font-mono text-xs font-normal text-muted-foreground">{customer.id}</span></h2>
        <p className="text-sm text-muted-foreground">{customer.city} · {customer.tier} · {customer.language}</p>
      </div>
      {!insurance && <NewOrder customerId={customer.id} onCreate={onCreate} />}
    </header>
    <Expandable title="Calls, newest first" empty="No calls yet." items={calls.map(call => ({ key: call.code, value: call }))}
      summary={call => <CallSummary call={call} />} detail={call => <CallDetail call={call} />} />
    {insurance
      ? <Table title="Claims · billed, paid, decision" empty="No claims." columns={['font-mono', '', 'text-right font-mono tabular-nums', 'text-right font-mono tabular-nums', '']}
        rows={orders.map(claim => ({ key: claim.id, cells: claimCells(claim) }))} />
      : <Table title="Orders, newest first" empty="No orders." columns={['font-mono', '', 'text-right font-mono tabular-nums', '', 'text-right text-muted-foreground']}
        rows={orders.map(order => ({ key: order.id, cells: [order.id, order.item, rupees(order.amount_inr), <Status key="s" value={order.status} />, when.format(new Date(order.status_at))] }))} />}
    <Table title={insurance ? 'Claim reviews' : 'Refunds'} empty={insurance ? 'No claim reviews.' : 'No refunds.'} columns={['font-mono', 'font-mono', 'text-right font-mono tabular-nums', '']}
      rows={refunds.map(refund => ({ key: refund.id, cells: [refund.id, refund.order_id, rupees(refund.amount_inr), <Status key="s" value={refund.status} />] }))} />
    <Expandable title="Tickets" empty="No tickets." items={tickets.map(ticket => ({ key: ticket.id, value: ticket }))}
      summary={ticket => <TicketSummary ticket={ticket} />}
      detail={ticket => <TicketDetail ticket={ticket} customer={customer} orders={orders} calls={calls} />} />
  </article>;
}

export default function CrmPage() {
  const [supportKey, setSupportKey] = useState(null);
  useEffect(() => setSupportKey(savedSupportKey()), []);
  const { enterprises, enterprise, select } = useEnterprises();
  const { data, error, reload } = useCrm(supportKey, enterprise?.id);
  const insurance = isInsurance(enterprise);

  function useKey(key) {
    saveSupportKey(key);
    setSupportKey(key);
  }

  async function createOrder(customerId, scenario) {
    await crmRequest('/api/crm/orders', supportKey, { method: 'POST', body: JSON.stringify({ customer_id: customerId, scenario }) });
    await reload();
  }

  return <div className="flex min-h-dvh flex-col">
    <AppHeader section="CRM" enterprise={enterprise}>
      <EnterpriseSwitch enterprises={enterprises} value={enterprise?.id} onChange={select} />
    </AppHeader>
    {error?.status === 403 ? <KeyForm title={`${enterprise?.name ?? 'Company'} CRM`} action="Open the CRM" onSubmit={useKey}
      message={supportKey ? 'That key was not accepted. Try again.' : 'Enter the support access key to see the CRM.'} />
      : error && !data ? <main className="mx-auto flex flex-1 flex-col items-center justify-center gap-3" role="alert">
        <p className="text-sm">{error.message}</p><Button variant="outline" onClick={reload}><RotateCw />Try again</Button></main>
        : !data ? <main className="mx-auto flex w-full max-w-[1100px] flex-col gap-6 px-6 py-8" aria-busy="true">
          <Skeleton className="h-8 w-56" /><Skeleton className="h-40 w-full" /><Skeleton className="h-40 w-full" /></main>
          : <main className="mx-auto flex w-full max-w-[1100px] flex-col gap-6 px-4 py-8 sm:px-6">
            <div className="flex items-end gap-4">
              <div>
                <p className="text-sm text-muted-foreground">{enterprise?.name} CRM sandbox · {insurance ? 'policyholders and claims' : 'live order status'} · updates every 10 seconds</p>
                <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">
                  {insurance ? 'Policyholders, calls, claims and tickets' : 'Customers, calls, orders and tickets'}</h1>
                <p className="mt-2 max-w-2xl text-sm text-muted-foreground">Each call shows here while it is live, with personal details hidden. Open a call or ticket for the full conversation.{!insurance && <> A new demo order becomes the customer&apos;s latest, so the next call starts from it.</>}</p>
              </div>
              <Button variant="outline" size="sm" className="ml-auto" onClick={reload}><RotateCw />Refresh</Button>
            </div>
            {data.customers.map(account => <Account key={account.customer.id} account={account} onCreate={createOrder} enterprise={enterprise} />)}
          </main>}
  </div>;
}
