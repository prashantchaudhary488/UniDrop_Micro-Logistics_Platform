import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { listParcels } from '../services/parcelService';
import { verifyCredential } from '../services/pickupService';
import { buttonClass, controlClass, primaryClass } from '../components/parcels/ParcelList';
import useParcelRequest from '../components/parcels/useParcelRequest';
import PickupCamera from '../components/parcels/PickupCamera';
import { verificationMessage } from '../components/parcels/pickupView';

export default function PickupDesk() {
  const [draft, setDraft] = useState('');
  const [search, setSearch] = useState('');
  const [parcel, setParcel] = useState('');
  const [method, setMethod] = useState('otp');
  const [value, setValue] = useState('');
  const [camera, setCamera] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const request = useRef(null);
  useEffect(() => () => request.current?.abort(), []);
  const load = useCallback(signal => listParcels('staff', { search, status: 'ready_for_pickup', page_size: 20 }, signal), [search, revision]);
  const { data, loading, error } = useParcelRequest(load);
  const onCameraResult = useCallback(failure => {
    setCamera(false);
    if (failure) {
      const { status, data } = failure.response || {};
      setFeedback({ text: verificationMessage(status, data?.error?.message) });
    } else {
      setFeedback({ text: 'Pickup verified. Parcel collected.', success: true });
      setParcel('');
      setValue('');
      setRevision(count => count + 1);
    }
  }, []);

  async function submit(event) {
    event.preventDefault();
    if (request.current || camera || !parcel || !value) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setCamera(false);
    setFeedback(null);
    try {
      await verifyCredential(parcel, method, value.trim(), controller.signal);
      if (!controller.signal.aborted) {
        setFeedback({ text: 'Pickup verified. Parcel collected.', success: true });
        setParcel('');
        setRevision(count => count + 1);
      }
    } catch (failure) {
      if (!controller.signal.aborted) {
        const { status, data: detail } = failure.response || {};
        setFeedback({ text: verificationMessage(status, detail?.error?.message) });
      }
    } finally {
      request.current = null;
      if (!controller.signal.aborted) { setBusy(false); setValue(''); }
    }
  }

  return <div className="mx-auto max-w-3xl space-y-6 p-5 sm:py-8">
    <Link to="/hub/parcels" className="text-sm font-semibold text-brand-800">Parcel inventory</Link>
    <h1 className="text-2xl font-extrabold">Pickup verification desk</h1>
    <form className="flex items-end gap-2" onSubmit={event => {
      event.preventDefault();
      setParcel(''); setCamera(false); setValue(''); setSearch(draft.trim()); setRevision(count => count + 1);
    }}>
      <label className="min-w-0 flex-1 text-sm font-semibold">Tracking number
        <input className={controlClass} value={draft} maxLength={64} onChange={event => setDraft(event.target.value)} />
      </label>
      <button className={buttonClass} disabled={busy}>Search</button>
    </form>
    {loading && <p role="status">Loading pickup-ready parcels…</p>}
    {error && <p role="alert">Parcel inventory is unavailable.</p>}
    {data && !data.items.length && <p role="status">No pickup-ready parcels match this search.</p>}
    {data?.total > data?.items.length && <p className="text-sm">Refine the tracking search to see more results.</p>}
    {feedback && <p role={feedback.success ? 'status' : 'alert'} className={feedback.success ? 'text-emerald-800' : 'text-rose-800'}>{feedback.text}</p>}
    <form onSubmit={submit} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5">
      <fieldset disabled={busy} className="space-y-4">
        <label className="block text-sm font-semibold">Parcel
          <select className={controlClass} value={parcel} onChange={event => { setParcel(event.target.value); setValue(''); setCamera(false); }} required>
            <option value="">Select a parcel</option>
            {data?.items.map(item => <option key={item.id} value={item.id}>{item.tracking_number || item.id}</option>)}
          </select>
        </label>
        <label className="block text-sm font-semibold">Verification method
          <select className={controlClass} value={method} onChange={event => {
            setMethod(event.target.value); setValue(''); setCamera(false);
          }}><option value="otp">OTP</option><option value="qr">QR</option></select>
        </label>
        {method === 'qr' && <button className={buttonClass} type="button" disabled={!parcel} onClick={() => setCamera(open => !open)}>
          {camera ? 'Stop camera' : 'Scan with camera'}
        </button>}
        {camera && <PickupCamera parcel={parcel} onResult={onCameraResult} />}
        <label className="block text-sm font-semibold">{method === 'qr' ? 'QR token (manual entry)' : 'Six-digit OTP'}
          <input className={controlClass} type="password" value={value} autoComplete="off" spellCheck={false}
            inputMode={method === 'otp' ? 'numeric' : 'text'} pattern={method === 'otp' ? '[0-9]{6}' : undefined}
            maxLength={method === 'otp' ? 6 : 81} required onChange={event => setValue(event.target.value)} />
        </label>
        <button className={primaryClass} disabled={busy || camera || !parcel || !value}>{busy ? 'Verifying…' : 'Verify and collect'}</button>
      </fieldset>
    </form>
  </div>;
}
