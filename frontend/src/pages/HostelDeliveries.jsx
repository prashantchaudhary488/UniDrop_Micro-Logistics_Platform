import React, { useCallback, useEffect, useRef, useState } from 'react';
import api from '../services/api';
import useParcelRequest from '../components/parcels/useParcelRequest';
import { buttonClass, controlClass } from '../components/parcels/ParcelList';

export default function HostelDeliveries({ runner = false }) {
  const [revision, setRevision] = useState(0);
  const [codes, setCodes] = useState({});
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const active = useRef(null);
  useEffect(() => () => active.current?.abort(), []);
  const load = useCallback(signal => api.get('/v1/hostel/operations', { signal }).then(r => r.data), [revision]);
  const { data, error, loading } = useParcelRequest(load);

  async function update(path, body, confirmText) {
    if (active.current || (confirmText && !window.confirm(confirmText))) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setNotice('');
    try {
      await api.post('/v1/hostel/' + path, body, { signal: controller.signal });
      if (!controller.signal.aborted) { setNotice('Updated.'); setRevision(value => value + 1); }
    } catch (failure) {
      if (!controller.signal.aborted) {
        setNotice({ 400: 'Incorrect hostel code.', 409: 'Code expired or delivery state changed.',
                    429: 'Verification temporarily locked.' }[failure.response?.status] || 'Could not update this delivery.');
        if (failure.response?.status === 409) setRevision(value => value + 1);
      }
    } finally {
      active.current = null;
      if (!controller.signal.aborted) { setCodes({}); setBusy(false); }
    }
  }

  return <section className="mx-auto max-w-5xl space-y-4 p-5">
    <h2 className="text-xl font-bold">{runner ? 'My assigned hostel batches' : 'Dispatch and delivery progress'}</h2>
    <button type="button" className={buttonClass} disabled={busy} onClick={() => setRevision(value => value + 1)}>Refresh batches</button>
    {loading && <p role="status">Loading batches…</p>}
    {error && <p role="alert">Hostel batches are unavailable.</p>}
    {notice && <p role="status">{notice}</p>}
    {data?.length === 0 && <p>No hostel batches to show.</p>}
    {data?.map(batch => <article key={batch.id} className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
      <h3 className="font-bold">{batch.hostel_name} · {batch.delivery_point}</h3>
      <p className="break-words text-sm">{batch.manifest} · {batch.total} parcels · {batch.returned} returned</p>
      <p className="text-sm font-semibold">{({prepared:'Awaiting dispatch',in_transit:'In progress',delivered:'Completed'})[batch.status]} · {batch.runner || 'No runner assigned'}</p>
      {!runner && batch.status === 'prepared' && <button className={buttonClass} type="button" disabled={busy || !batch.runner}
        onClick={() => update('batches/' + batch.id + '/dispatch', null, 'Dispatch this hostel batch?')}>Dispatch batch</button>}
      {batch.tasks.map(task => <div key={task.id} className="space-y-2 border-t pt-3">
        <p className="break-words text-sm">{task.tracking || 'Unlabeled parcel'} · {task.recipient} · Room {task.room} · {task.state}</p>
        {runner && batch.status === 'in_transit' && task.state !== 'delivered' && <form className="flex flex-wrap items-end gap-2"
          onSubmit={event => { event.preventDefault(); update('deliveries/' + task.id + '/handover', { otp: codes[task.id] }); }}>
          <label className="text-sm">Hostel OTP
            <input type="password" className={controlClass} autoComplete="off" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required
              value={codes[task.id] || ''} onChange={event => setCodes(values => ({ ...values, [task.id]: event.target.value }))} />
          </label>
          <button className={buttonClass} disabled={busy}>Confirm handover</button>
          {task.state === 'pending' && <button className={buttonClass} disabled={busy} type="button"
            onClick={() => update('deliveries/' + task.id + '/exception', null, 'Report a failed delivery?')}>Report failure</button>}
        </form>}
        {!runner && task.state === 'failed' && <button className={buttonClass} disabled={busy} type="button"
          onClick={() => update('deliveries/' + task.id + '/return', null, 'Confirm the parcel is back at the hub?')}>Return to hub</button>}
      </div>)}
    </article>)}
  </section>;
}
