import React, { useCallback, useRef, useState } from 'react';
import { notificationHistory, reissueCredential } from '../../services/pickupService';
import { buttonClass, controlClass, primaryClass } from './ParcelList';
import useParcelRequest from './useParcelRequest';
import { formatParcelDate } from './parcelView';

const labels = {
  pending: 'Pending scheduling', scheduled: 'Scheduled', mock_logged: 'Mock logged',
  mock_dispatched: 'Mock receipt', whatsapp_sent: 'WhatsApp sent',
  whatsapp_delivered: 'WhatsApp delivered', failed: 'Failed or cancelled',
};
const empty = { status: '', parcel_id: '', date_from: '', date_to: '' };

export default function NotificationHistory({ admin = false }) {
  const [draft, setDraft] = useState(empty);
  const [filters, setFilters] = useState(empty);
  const [cursors, setCursors] = useState([null]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const pending = useRef(false);
  const before = cursors.at(-1);
  const load = useCallback(signal => notificationHistory({
    status: filters.status || undefined, parcel_id: filters.parcel_id || undefined,
    date_from: filters.date_from ? filters.date_from + 'T00:00:00+05:30' : undefined,
    date_to: filters.date_to ? filters.date_to + 'T23:59:59.999999+05:30' : undefined, before,
  }, signal), [filters, before]);
  const { data, loading, error } = useParcelRequest(load);

  async function reissue(id) {
    if (pending.current || !window.confirm('Queue a new pickup credential for this parcel?')) return;
    pending.current = true;
    setBusy(true);
    try {
      await reissueCredential(id);
      setNotice({ message: 'Reissue queued.' });
      setFilters(state => ({ ...state }));
    } catch {
      setNotice({ message: 'Reissue unavailable. The credential may still be valid or in cooldown.', error: true });
    } finally { pending.current = false; setBusy(false); }
  }

  return <section className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
    <h2 className="text-lg font-bold">Notification history</h2>
    <form className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" onSubmit={event => {
      event.preventDefault();
      setCursors([null]); setFilters({ ...draft, parcel_id: draft.parcel_id.trim() });
    }}>
      <label className="text-sm font-semibold">Status
        <select className={controlClass} value={draft.status} onChange={e => setDraft({ ...draft, status: e.target.value })}>
          <option value="">All statuses</option>
          {Object.entries(labels).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
        </select>
      </label>
      {admin && <label className="text-sm font-semibold">Parcel ID
        <input className={controlClass} value={draft.parcel_id} maxLength={36} onChange={e => setDraft({ ...draft, parcel_id: e.target.value })} />
      </label>}
      <label className="text-sm font-semibold">From (IST)
        <input className={controlClass} type="date" value={draft.date_from} onChange={e => setDraft({ ...draft, date_from: e.target.value })} />
      </label>
      <label className="text-sm font-semibold">To (IST)
        <input className={controlClass} type="date" value={draft.date_to} onChange={e => setDraft({ ...draft, date_to: e.target.value })} />
      </label>
      <button className={primaryClass}>Apply filters</button>
    </form>
    {loading && <p role="status">Loading notifications…</p>}
    {error && <p role="alert">Notification history is unavailable. Check the filters and try again.</p>}
    {notice && <p role={notice.error ? 'alert' : 'status'}>{notice.message}</p>}
    {data?.items.length === 0 && <p role="status">No matching notifications.</p>}
    <ul className="divide-y divide-slate-200">
      {data?.items.map(row => <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
        <div>
          <p className="font-semibold">{labels[row.delivery_status]} {row.mock_flag && '· Mock only'}</p>
          <p className="break-all">Parcel {row.parcel_id}</p>
          <p className="text-slate-600">Created {formatParcelDate(row.created_at)} · Scheduled {formatParcelDate(row.scheduled_for)}</p>
          {row.sent_at && <p className="text-slate-600">{row.mock_flag ? 'Mock receipt' : 'Sent'} {formatParcelDate(row.sent_at)}</p>}
        </div>
        {admin && row.delivery_status === 'mock_dispatched' && <button className={buttonClass} disabled={busy}
          onClick={() => reissue(row.parcel_id)}>Request reissue</button>}
      </li>)}
    </ul>
    <nav aria-label="Notification pages" className="flex gap-2">
      <button className={buttonClass} disabled={cursors.length === 1 || loading} onClick={() => setCursors(cursors.slice(0, -1))}>Previous</button>
      <button className={buttonClass} disabled={!data?.next_cursor || loading} onClick={() => setCursors([...cursors, data.next_cursor])}>Next</button>
    </nav>
  </section>;
}
