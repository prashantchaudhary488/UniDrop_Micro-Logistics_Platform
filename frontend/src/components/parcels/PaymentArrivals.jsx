import React, { useCallback, useEffect, useRef, useState } from 'react';
import api from '../../services/api';
import useParcelRequest from './useParcelRequest';
import { buttonClass, controlClass } from './ParcelList';

const root = '/v1/payments';
const statuses = ['pending', 'confirmed', 'failed', 'cancelled', 'received'];
const actions = { pending: ['confirm', 'fail', 'cancel'], failed: ['reattempt', 'cancel'],
  confirmed: ['receive', 'cancel'] };

export default function PaymentArrivals({ staff = false, admin = false }) {
  const [tracking, setTracking] = useState('');
  const [status, setStatus] = useState('');
  const [query, setQuery] = useState({ offset: 0 });
  const [revision, setRevision] = useState(0);
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const load = useCallback(signal => api.get(root + (staff ? '/staff' : '/my'), { params: query, signal })
    .then(response => response.data), [staff, query, revision]);
  const { data, loading, error } = useParcelRequest(load);
  const [metrics, setMetrics] = useState(null);
  useEffect(() => {
    if (!admin) return;
    const controller = new AbortController();
    api.get(root + '/metrics', { signal: controller.signal })
      .then(response => { if (!controller.signal.aborted) setMetrics(response.data); })
      .catch(() => { if (!controller.signal.aborted) setMetrics({ unavailable: true }); });
    return () => controller.abort();
  }, [admin, revision]);

  async function update(item, action) {
    if (lock.current) return;
    const mismatch = item.expected_amount != null && Number(item.expected_amount) !== Number(item.actual_amount);
    const prompts = {
      confirm: mismatch ? 'Confirm that you reviewed the amount difference and verified the courier’s payment confirmation?'
        : 'Confirm that the courier verified payment?',
      receive: 'Confirm physical receipt of this paid parcel?',
      reattempt: 'Record a courier reattempt and show the student a new payment request?',
    };
    const reason = ['fail', 'cancel'].includes(action) ? window.prompt('Reason (no financial or personal details)')?.trim() : null;
    if (['fail', 'cancel'].includes(action) ? !reason : !window.confirm(prompts[action])) return;
    lock.current = true;
    setBusy(true);
    setMessage(null);
    try {
      await api.post(root + '/staff/' + item.id, { action, reason, confirmed: ['receive', 'confirm'].includes(action), reviewed: mismatch });
      setMessage({ text: 'Payment coordination updated.' });
    } catch (error) {
      setMessage({ error: true, text: error.response?.status === 409
        ? 'The arrival or declaration changed. Review its current status.' : 'Unable to update this arrival. Check its status before retrying.' });
    } finally {
      lock.current = false;
      setBusy(false);
      setRevision(value => value + 1);
    }
  }

  return <section className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 sm:p-6">
    <h2 className="text-xl font-bold">{staff ? 'COD arrival coordination' : 'Courier payment requests'}</h2>
    <p className="text-sm text-slate-600">Pay the courier directly through their official method, or arrange in-person payment or a courier reattempt. UniDrop does not collect payments.</p>
    {admin && <div className="text-sm">{metrics?.unavailable ? 'Payment metrics unavailable.' : !metrics ? 'Loading payment metrics…' :
      <dl className="grid gap-2 sm:grid-cols-3">
        {Object.entries({ prepaid_parcels: 'Prepaid parcels', cod_parcels: 'Received COD parcels', pending: 'Pending COD',
          confirmed: 'Confirmed COD', failed_or_cancelled: 'Failed or cancelled', confirmed_value: 'Confirmed COD value (INR)',
          average_confirmation_seconds: 'Average confirmation time (seconds)' }).map(([key, label]) =>
          <div key={key} className="rounded-lg bg-slate-50 p-2"><dt>{label}</dt>
            <dd className="font-bold">{metrics[key] ?? 'Insufficient data'}</dd></div>)}
      </dl>}</div>}
    <form className="flex flex-wrap items-end gap-3" onSubmit={event => {
      event.preventDefault();
      setQuery({ tracking: tracking.trim() || undefined, status: status || undefined, offset: 0 });
    }}>
      <label>Tracking number<input className={controlClass} value={tracking} maxLength={64} onChange={event => setTracking(event.target.value)} /></label>
      <label>Status<select className={controlClass} value={status} onChange={event => setStatus(event.target.value)}>
        <option value="">All statuses</option>{statuses.map(value => <option key={value}>{value}</option>)}
      </select></label>
      <button className={buttonClass}>Apply filters</button>
      <button type="button" className={buttonClass} disabled={loading} onClick={() => setRevision(value => value + 1)}>Refresh requests</button>
    </form>
    {loading && <p role="status">Loading payment requests…</p>}
    {error && <p role="alert">Payment requests are unavailable.</p>}
    {message && <p role={message.error ? 'alert' : 'status'}>{message.text}</p>}
    {data?.items.length === 0 && <p>No payment requests found.</p>}
    {data?.items.map(item => <article key={item.id} className="space-y-2 border-t border-slate-100 pt-3">
      <div className="flex flex-wrap items-center gap-2"><strong className="break-all">{item.tracking_number} · {item.courier}</strong>
        <span className="rounded-full bg-brand-50 px-3 py-1 text-sm capitalize text-brand-800">{item.status}</span></div>
      <p className="text-sm">Actual COD: INR {item.actual_amount}{item.expected_amount != null && ' · Expected: INR ' + item.expected_amount}</p>
      <p className="text-sm">Requested {new Date(item.requested_at).toLocaleString()}</p>
      {item.reason && <p className="text-sm break-words">{item.reason}</p>}
      <details className="text-sm"><summary>Request history</summary><ul>{item.history?.map(event =>
        <li key={event.event + event.at}>{event.event} · {new Date(event.at).toLocaleString()}</li>)}</ul></details>
      {staff && <div className="flex flex-wrap gap-2">{actions[item.status]?.map(action =>
        <button key={action} type="button" className={buttonClass + ' capitalize'} disabled={busy}
          onClick={() => update(item, action)}>{action === 'receive' ? 'Confirm receipt' : action}</button>)}</div>}
    </article>)}
    <nav aria-label="Payment request pages" className="flex gap-2">
      <button className={buttonClass} disabled={loading || query.offset === 0} onClick={() => setQuery({ ...query, offset: query.offset - 50 })}>Previous</button>
      <button className={buttonClass} disabled={loading || !data?.has_more || query.offset >= 25000} onClick={() => setQuery({ ...query, offset: query.offset + 50 })}>Next</button>
    </nav>
  </section>;
}
