'use client';

import { useCallback, useEffect, useState } from 'react';
import { LoaderCircle, Plus, RotateCw } from 'lucide-react';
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
  const { customer, orders, refunds, tickets } = account;
  const insurance = isInsurance(enterprise);
  return <article className="flex flex-col gap-5 border-t pt-6">
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 className="font-semibold">{customer.name} <span className="font-mono text-xs font-normal text-muted-foreground">{customer.id}</span></h2>
        <p className="text-sm text-muted-foreground">{customer.city} · {customer.tier} · {customer.language}</p>
      </div>
      {!insurance && <NewOrder customerId={customer.id} onCreate={onCreate} />}
    </header>
    {insurance
      ? <Table title="Claims · billed, paid, decision" empty="No claims." columns={['font-mono', '', 'text-right font-mono tabular-nums', 'text-right font-mono tabular-nums', '']}
        rows={orders.map(claim => ({ key: claim.id, cells: claimCells(claim) }))} />
      : <Table title="Orders, newest first" empty="No orders." columns={['font-mono', '', 'text-right font-mono tabular-nums', '', 'text-right text-muted-foreground']}
        rows={orders.map(order => ({ key: order.id, cells: [order.id, order.item, rupees(order.amount_inr), <Status key="s" value={order.status} />, when.format(new Date(order.status_at))] }))} />}
    <div className="grid gap-5 lg:grid-cols-2">
      <Table title={insurance ? 'Claim reviews' : 'Refunds'} empty={insurance ? 'No claim reviews.' : 'No refunds.'} columns={['font-mono', 'font-mono', 'text-right font-mono tabular-nums', '']}
        rows={refunds.map(refund => ({ key: refund.id, cells: [refund.id, refund.order_id, rupees(refund.amount_inr), <Status key="s" value={refund.status} />] }))} />
      <Table title="Tickets" empty="No tickets." columns={['font-mono', '', 'text-muted-foreground', '']}
        rows={tickets.map(ticket => ({ key: ticket.id, cells: [ticket.id, ticket.title, `${ticket.team} · ${ticket.priority}`, <Status key="s" value={ticket.status} />] }))} />
    </div>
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
                  {insurance ? 'Policyholders, claims, claim reviews and tickets' : 'Customers, orders, refunds and tickets'}</h1>
                <p className="mt-2 max-w-2xl text-sm text-muted-foreground">{insurance
                  ? 'Claim reviews and tickets appear here when a rep raises them on a call.'
                  : <>Refunds and tickets appear here when a rep files them on a call. A new demo order becomes the customer&apos;s latest, so the next call starts from it.</>}</p>
              </div>
              <Button variant="outline" size="sm" className="ml-auto" onClick={reload}><RotateCw />Refresh</Button>
            </div>
            {data.customers.map(account => <Account key={account.customer.id} account={account} onCreate={createOrder} enterprise={enterprise} />)}
          </main>}
  </div>;
}
