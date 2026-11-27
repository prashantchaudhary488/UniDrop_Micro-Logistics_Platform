import React, { useCallback, useEffect, useRef, useState } from 'react';
import { hostelRequest, changeHostelRequest } from '../../services/hostelService';
import useParcelRequest from './useParcelRequest';
import { buttonClass, primaryClass } from './ParcelList';

const labels = { none: 'No request', requested: 'Requested', assigned: 'Added to a prepared batch', cancelled: 'Cancelled' };

export default function HostelRequest({ id, onRefresh }) {
  const [revision, setRevision] = useState(0);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);
  const inFlight = useRef(null);
  useEffect(() => () => inFlight.current?.abort(), []);
  const load = useCallback(signal => hostelRequest(id, signal), [id, revision]);
  const { data, loading, error } = useParcelRequest(load);

  async function submit(cancel) {
    if (inFlight.current) return;
    const controller = new AbortController();
    inFlight.current = controller;
    setSaving(true);
    setMessage(null);
    try {
      await changeHostelRequest(id, cancel, controller.signal);
      if (!controller.signal.aborted) setMessage({ text: cancel ? 'Request cancelled.' : 'Hostel delivery requested.' });
    } catch (failure) {
      if (!controller.signal.aborted) setMessage({ error: true, text: failure.response?.status === 409
        ? 'Parcel eligibility changed. Review the refreshed status.' : 'Could not update your request.' });
    } finally {
      if (!controller.signal.aborted) { setSaving(false); setRevision(value => value + 1); }
      inFlight.current = null;
    }
  }

  return <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
    <h2 className="font-bold">Hostel delivery</h2>
    {loading && <p role="status">Loading hostel request…</p>}
    {error && <div><p role="alert">Hostel request is unavailable.</p>
      <button type="button" className={buttonClass} onClick={() => setRevision(value => value + 1)}>Retry</button></div>}
    {message && <p role={message.error ? 'alert' : 'status'}>{message.text}</p>}
    {data && <>
      <p className="text-sm">{data.hostel_name ? [data.hostel_name, data.room_number && `Room ${data.room_number}`, data.delivery_point].filter(Boolean).join(' · ') : 'No active hostel is linked to your profile.'}</p>
      <p className="text-sm font-semibold">{labels[data.status]}</p>
      {data.can_request && <button className={primaryClass} type="button" disabled={saving} onClick={() => submit(false)}>Request hostel delivery</button>}
      {data.can_cancel && <button className={buttonClass} type="button" disabled={saving} onClick={() => submit(true)}>Cancel hostel request</button>}
      {data.can_cancel && <p className="text-sm">Central hub pickup remains available before dispatch.</p>}
      {!data.can_request && !data.can_cancel && <button className="text-sm text-brand-800" type="button" onClick={onRefresh}>Refresh parcel</button>}
    </>}
  </section>;
}
