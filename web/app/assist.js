import { useState } from 'react';

const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
const clock = new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' });
const ACTION_LABELS = { refund: 'Initiate refund', escalate: 'Escalate matter' };
const STATUS_MESSAGES = {
  idle: 'Order details and policies will appear after the customer’s first turn.',
  loading: 'Looking up relevant details…',
  no_match: 'No matching order details or policies for this turn.',
  error: 'The lookup failed. Ask the customer to repeat their question or type it again.',
};

export default function AgentAssist({ lookup, mode, customerTurn, onUseReply, canUseReply, pending, records, onAction }) {
  const [choice, setChoice] = useState(null);
  const [delivery, setDelivery] = useState(false);
  const [payment, setPayment] = useState(false);
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState('');
  const current = choice?.turnId === lookup?.turn_id && !pending ? choice : null;

  async function confirmAction(event) {
    event.preventDefault();
    setSaving(true);
    setActionError('');
    try {
      await onAction({
        kind: current.kind, order_id: current.order_id, turn_id: current.turnId,
        delivery_verified: delivery, payment_verified: payment,
      });
      setChoice(null);
    } catch (error) {
      setActionError(error.message);
    } finally {
      setSaving(false);
    }
  }
  const status = lookup?.status ?? 'idle';
  return <aside className="panel evidence" aria-label="Support evidence">
    <div className="panel-title"><h2>Agent assist</h2><span className="source">{mode === 'local' ? 'Simulated lookup' : 'Gemini'}</span></div>
    <div className="evidence-body" aria-live="polite">
      {STATUS_MESSAGES[status] && <p className={'empty ' + (status === 'error' ? 'error' : '')}>{STATUS_MESSAGES[status]}</p>}
      {customerTurn && <section className="latest-question">
        <h3>Latest customer message</h3><p lang={customerTurn.language}>{customerTurn.text}</p>
      </section>}
      {pending && status !== 'loading' && <p className="muted">Checking the latest conversation turn…</p>}
      {lookup?.suggestion && <section className="suggestion">
        <h3>{lookup.decision ? 'Recommended action' : 'What to check'}</h3><p>{lookup.suggestion}</p>
      </section>}
      {lookup?.reply_draft && <section className="reply-draft">
        <h3>Suggested reply</h3><p>{lookup.reply_draft}</p>
        <button type="button" onClick={() => onUseReply(lookup.reply_draft)} disabled={!canUseReply}>Use in reply</button>
      </section>}
      {Boolean(lookup?.available_actions?.length) && <section className="case-actions">
        <h3>Case actions</h3>
        <div className="action-buttons">{lookup.available_actions.map(action =>
          <button type="button" key={action.kind} disabled={pending || saving} onClick={() => {
            setChoice({ ...action, turnId: lookup.turn_id });
            setDelivery(false);
            setPayment(false);
            setActionError('');
          }}>{ACTION_LABELS[action.kind]}</button>
        )}</div>
        {current && <form className="action-confirm" onSubmit={confirmAction}>
          <p><strong>{ACTION_LABELS[current.kind]}</strong> for {current.order_id}
            {current.kind === 'refund' && ' · ' + money.format(current.amount_inr)}</p>
          <p className="muted">Demo record only.</p>
          {current.kind === 'refund' && <>
            <label><input type="checkbox" checked={delivery} onChange={event => setDelivery(event.target.checked)} />I verified the delivery is missing</label>
            <label><input type="checkbox" checked={payment} onChange={event => setPayment(event.target.checked)} />I verified the payment and amount</label>
          </>}
          <div className="action-buttons">
            <button className="primary" disabled={saving || (current.kind === 'refund' && !(delivery && payment))}>
              {saving ? 'Saving…' : 'Confirm ' + (current.kind === 'refund' ? 'refund request' : 'escalation')}
            </button>
            <button type="button" disabled={saving} onClick={() => setChoice(null)}>Cancel</button>
          </div>
        </form>}
        {actionError && <p className="error" role="alert">{actionError}</p>}
      </section>}
      {Boolean(records?.length) && <section className="case-actions">
        <h3>Recorded actions</h3>
        <ul>{records.map(item => <li key={item.id}>
          <strong>{item.kind === 'refund' ? 'Refund pending review' : 'Escalation open'}</strong>
          <span className="record-id">{item.id} · {item.order_id}</span>
        </li>)}</ul>
      </section>}
      {Boolean(lookup?.evidence?.length) && <h3 className="evidence-label">Order facts and policies</h3>}
      {lookup?.evidence?.map(({ kind, data }) => <section className="evidence-row" key={kind + data.id}>
        {kind === 'order' && <>
          <h4>Order <span className="record-id">#{data.id}</span></h4>
          <p>{data.item}</p><dl><div><dt>Status</dt><dd>{data.status}</dd></div>
            <div><dt>Total</dt><dd>{money.format(data.amount_inr)}</dd></div>
            <div><dt>Status updated</dt><dd>{clock.format(new Date(data.status_at))} IST</dd></div></dl>
        </>}
        {kind === 'customer' && <>
          <h4>Customer <span className="record-id">{data.id}</span></h4>
          <p>{data.name} <span className="muted">· {data.city}</span></p>
          <p className="muted">{data.tier} member</p>
        </>}
        {kind === 'policy' && <details open>
          <summary><span>{data.title}</span><small>{data.section}</small></summary>
          <p>{data.body}</p>
        </details>}
      </section>)}
    </div>
  </aside>;
}
