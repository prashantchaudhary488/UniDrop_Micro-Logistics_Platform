import HostelDeliveries from './HostelDeliveries';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { hostelOverview, prepareBatch, assignRunner } from '../services/hostelService';
import useParcelRequest from '../components/parcels/useParcelRequest';
import { buttonClass, controlClass, primaryClass } from '../components/parcels/ParcelList';

function RunnerSelect({ runners, value, onChange }) {
  return <label className="block text-sm font-semibold">Runner
    <select className={controlClass} value={value} onChange={event => onChange(event.target.value)}>
      <option value="">Unassigned</option>
      {runners.map(runner => <option key={runner.id} value={runner.id}>{runner.name}</option>)}
    </select>
  </label>;
}

export default function HostelLogistics() {
  const [revision, setRevision] = useState(0);
  const [preview, setPreview] = useState(null);
  const [runner, setRunner] = useState('');
  const [selected, setSelected] = useState({});
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null);
  const inFlight = useRef(null);
  useEffect(() => () => inFlight.current?.abort(), []);
  const load = useCallback(signal => hostelOverview(signal), [revision]);
  const { data, loading, error } = useParcelRequest(load);

  async function mutate(action, success) {
    if (inFlight.current) return;
    const controller = new AbortController();
    inFlight.current = controller;
    setSaving(true);
    setNotice(null);
    try {
      await action(controller.signal);
      if (!controller.signal.aborted) {
        setNotice({ text: success });
        setPreview(null);
        setSelected({});
        setRevision(value => value + 1);
      }
    } catch (failure) {
      if (!controller.signal.aborted) {
        const conflict = failure.response?.status === 409;
        setNotice({ error: true, text: conflict ? 'The selection changed. Review the refreshed list.' : 'Could not confirm the update. Retry or refresh.' });
        if (conflict) { setPreview(null); setRevision(value => value + 1); }
      }
    } finally {
      if (!controller.signal.aborted) setSaving(false);
      inFlight.current = null;
    }
  }

  return <div className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6">
    <h1 className="text-2xl font-extrabold">Hostel logistics</h1>
    {loading && <p role="status">Loading hostel requests…</p>}
    {error && <div><p role="alert">Hostel logistics is unavailable.</p>
      <button className={buttonClass} type="button" onClick={() => setRevision(value => value + 1)}>Retry</button></div>}
    {notice && <p role={notice.error ? 'alert' : 'status'}>{notice.text}</p>}
    {data && <>
      <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
        <h2 className="font-bold">Pending requests</h2>
        <p className="text-sm text-slate-600">Up to {data.capacity} parcels per batch.</p>
        {!data.groups.length && <p role="status">No eligible requests.</p>}
        {data.groups.map(group => <div className="space-y-2 border-t py-3" key={group.hostel_id}>
          <h3 className="font-semibold">{group.hostel_name} · {group.count} pending</h3>
          {group.suggested_batches.map(items => <button key={items[0].parcel_id} className={buttonClass} type="button"
            disabled={saving} onClick={() => {
              setRunner('');
              setPreview({ id: crypto.randomUUID(), hostel: group, items });
            }}>Preview {items.length} parcel{items.length === 1 ? '' : 's'}</button>)}
        </div>)}
      </section>
      {preview && <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
        <h2 className="font-bold">Batch preview · {preview.hostel.hostel_name}</h2>
        <ul className="space-y-1 text-sm">
          {preview.items.map(item => <li key={item.parcel_id} className="break-words">
            {item.tracking_number || 'Unlabeled parcel'} · {item.recipient} · Room {item.room_number}
          </li>)}
        </ul>
        <fieldset disabled={saving} className="space-y-3">
          <RunnerSelect runners={data.runners} value={runner} onChange={setRunner} />
          <div className="flex flex-wrap gap-2">
            <button className={primaryClass} type="button" onClick={() => mutate(signal => prepareBatch({
              batch_id: preview.id, hostel_block_id: preview.hostel.hostel_id, runner_id: runner || null,
              parcel_ids: preview.items.map(item => item.parcel_id),
            }, signal), 'Batch prepared.')}>{saving ? 'Saving…' : 'Confirm batch'}</button>
            <button className={buttonClass} type="button" onClick={() => setPreview(null)}>Close preview</button>
          </div>
        </fieldset>
      </section>}
      <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
        <h2 className="font-bold">Prepared batches</h2>
        {!data.batches.length && <p role="status">No prepared batches.</p>}
        {data.batches.map(batch => <div key={batch.id} className="space-y-2 border-t py-3">
          <p className="font-semibold">{batch.hostel_name} · {batch.count} parcels</p>
          <p className="break-all text-sm">{batch.manifest}</p>
          <fieldset disabled={saving} className="flex flex-wrap items-end gap-2">
            <RunnerSelect runners={data.runners} value={selected[batch.id] ?? batch.runner_id ?? ''}
              onChange={value => setSelected(old => ({ ...old, [batch.id]: value }))} />
            <button className={buttonClass} type="button" disabled={!selected[batch.id] || selected[batch.id] === batch.runner_id}
              onClick={() => mutate(signal => assignRunner(batch.id, selected[batch.id], signal), 'Runner assigned.')}>Assign runner</button>
          </fieldset>
        </div>)}
      </section>
    </>}
    <HostelDeliveries key={revision} />
  </div>;
}
