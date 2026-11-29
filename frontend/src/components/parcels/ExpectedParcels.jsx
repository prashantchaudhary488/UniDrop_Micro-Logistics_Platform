import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../../services/api';
import { buttonClass, controlClass, primaryClass } from './ParcelList';

const root = '/v1/expected-parcels';
const empty = { shopping_platform: '', courier_name: '', tracking_number: '', expected_delivery_date: '',
  payment_type: 'unknown', expected_cod_amount: '', notes: '' };
const statuses = ['expected', 'matched', 'received', 'cancelled', 'expired'];
const payments = ['prepaid', 'cod', 'unknown'];

export default function ExpectedParcels({ staff = false }) {
  const [filters, setFilters] = useState({ tracking: '', status: '', payment: '', delivery_date: '' });
  const [query, setQuery] = useState({ page: 1 });
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState(null);
  const [loadError, setLoadError] = useState(false);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    setResult(null);
    setLoadError(false);
    api.get(root + (staff ? '/staff' : '/my'), { params: query, signal: controller.signal })
      .then(({ data }) => { if (!controller.signal.aborted) setResult(data); })
      .catch(() => { if (!controller.signal.aborted) setLoadError(true); });
    return () => controller.abort();
  }, [query, revision, staff]);

  async function save(item, cancel = false) {
    if (busy || (cancel && !window.confirm('Cancel this expected parcel?'))) return;
    setBusy(true);
    setMessage(null);
    try {
      if (cancel) await api.post(root + '/my/' + item.id + '/cancel');
      else {
        const { id, ...fields } = item;
        const payload = { ...fields, expected_cod_amount: fields.payment_type === 'cod' ? fields.expected_cod_amount : null };
        if (id) await api.put(root + '/my/' + id, payload);
        else await api.post(root + '/my', payload);
      }
      setForm(null);
      setMessage({ text: cancel ? 'Expected parcel cancelled.' : 'Expected parcel saved.' });
      setRevision(value => value + 1);
    } catch (error) {
      const code = error.response?.status;
      setMessage({ error: true, text: code === 409 ? 'Duplicate tracking number or request no longer editable.'
        : code === 422 ? 'Review the tracking number, delivery date and declared COD amount.'
        : 'Unable to save the expected parcel.' });
      if (code === 409) setRevision(value => value + 1);
    } finally { setBusy(false); }
  }

  const field = (name, value) => setForm(current => ({ ...current, [name]: value }));
  const editable = item => item.status === 'expected';
  return <section id="expected-parcels" className="scroll-mt-28 space-y-4 rounded-2xl border border-slate-200 bg-white p-4 sm:p-6">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-xl font-bold">{staff ? 'Expected arrivals' : 'Expected parcels'}</h2>
      {staff ? <Link to="/hub/scan" className={buttonClass}>Open parcel intake</Link> :
        <button type="button" className={primaryClass} disabled={busy} onClick={() => setForm({ ...empty })}>Register expected parcel</button>}
    </div>
    <p className="text-sm text-slate-600">Declarations are separate from parcels received at the hub. Payment details are student declarations.</p>
    <form className="flex flex-wrap items-end gap-3" onSubmit={event => {
      event.preventDefault();
      setQuery({ page: 1, ...Object.fromEntries(Object.entries(filters).filter(([, value]) => value)) });
    }}>
      <label>Tracking number<input type="search" maxLength={64} className={controlClass} value={filters.tracking} onChange={e => setFilters({ ...filters, tracking: e.target.value })} /></label>
      <label>Status<select className={controlClass} value={filters.status} onChange={e => setFilters({ ...filters, status: e.target.value })}>
        <option value="">All statuses</option>{statuses.map(value => <option key={value}>{value}</option>)}
      </select></label>
      {staff && <>
        <label>Payment type<select className={controlClass} value={filters.payment} onChange={e => setFilters({ ...filters, payment: e.target.value })}>
          <option value="">All types</option>{payments.map(value => <option key={value}>{value}</option>)}
        </select></label>
        <label>Expected delivery<input type="date" className={controlClass} value={filters.delivery_date} onChange={e => setFilters({ ...filters, delivery_date: e.target.value })} /></label>
      </>}
      <button className={buttonClass}>Apply filters</button>
    </form>
    {form && <form className="grid gap-3 rounded-xl border border-slate-200 p-4 sm:grid-cols-2" onSubmit={event => { event.preventDefault(); save(form); }}>
      <label>Shopping platform
        <input required list="expected-platforms" maxLength={64} className={controlClass} value={form.shopping_platform} onChange={e => field('shopping_platform', e.target.value)} />
        <datalist id="expected-platforms">{['Amazon', 'Flipkart', 'Meesho', 'Myntra', 'Other'].map(name => <option key={name} value={name} />)}</datalist>
      </label>
      <label>Courier (optional)<input maxLength={64} className={controlClass} value={form.courier_name || ''} onChange={e => field('courier_name', e.target.value)} /></label>
      <label>Tracking or AWB number<input required minLength={3} maxLength={64} className={controlClass} value={form.tracking_number} onChange={e => field('tracking_number', e.target.value)} /></label>
      <label>Expected delivery<input required type="date" className={controlClass} value={form.expected_delivery_date} onChange={e => field('expected_delivery_date', e.target.value)} /></label>
      <label>Payment type<select className={controlClass} value={form.payment_type} onChange={e => field('payment_type', e.target.value)}>
        {payments.map(value => <option key={value}>{value}</option>)}
      </select></label>
      {form.payment_type === 'cod' && <label>Declared COD amount (INR)<input required type="number" min="0.01" max="9999999999.99" step="0.01" className={controlClass} value={form.expected_cod_amount || ''} onChange={e => field('expected_cod_amount', e.target.value)} /></label>}
      <label className="sm:col-span-2">Notes (optional)<textarea maxLength={500} className={controlClass} value={form.notes || ''} onChange={e => field('notes', e.target.value)} /></label>
      <div className="flex flex-wrap gap-2">
        <button className={primaryClass} disabled={busy}>{busy ? 'Saving…' : 'Save declaration'}</button>
        <button type="button" className={buttonClass} disabled={busy} onClick={() => setForm(null)}>Close</button>
      </div>
    </form>}
    {message && <p role={message.error ? 'alert' : 'status'}>{message.text}</p>}
    {loadError ? <p role="alert">Expected parcels are unavailable. Check the filters and retry.</p> :
      !result ? <p role="status">Loading expected parcels…</p> :
        !result.items.length && <p>No expected parcels found.</p>}
    {result?.items.map(item => <article key={item.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 py-3">
      <div className="min-w-0">
        <h3 className="break-all font-semibold">{item.tracking_number} · {item.shopping_platform}</h3>
        <p className="text-sm text-slate-600">{item.expected_delivery_date} · Declared {item.payment_type}
          {item.expected_cod_amount && ' · INR ' + item.expected_cod_amount}{item.courier_name && ' · ' + item.courier_name}</p>
        {staff && <p className="text-sm">{item.recipient_name}</p>}
        {!staff && item.notes && <p className="break-words text-sm">{item.notes}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-full bg-brand-50 px-3 py-1 text-sm font-semibold capitalize text-brand-800">{item.status}</span>
        {staff && editable(item) && <Link className={buttonClass} to={'/hub/scan?tracking=' + encodeURIComponent(item.tracking_number)}>Review in intake</Link>}
        {!staff && editable(item) && <>
          <button className={buttonClass} disabled={busy} onClick={() => setForm({
            id: item.id, ...Object.fromEntries(Object.keys(empty).map(key => [key, item[key]])),
          })}>Edit</button>
          <button className={buttonClass} disabled={busy} onClick={() => save(item, true)}>Cancel</button>
        </>}
      </div>
    </article>)}
    <nav aria-label="Expected parcel pages" className="flex gap-2">
      <button type="button" className={buttonClass} disabled={query.page <= 1 || !result} onClick={() => setQuery({ ...query, page: query.page - 1 })}>Previous</button>
      <button type="button" className={buttonClass} disabled={!result?.has_more || query.page >= 500} onClick={() => setQuery({ ...query, page: query.page + 1 })}>Next</button>
    </nav>
  </section>;
}
