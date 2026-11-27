import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { getParcel, updateParcelStatus } from '../../services/parcelService';
import { buttonClass, controlClass, ParcelStatusBadge, primaryClass } from './ParcelList';
import { formatParcelDate, makeStatusUpdate, parcelError, parcelEvents, shelfLabel, statusLabel } from './parcelView';
import HostelCredential from './HostelCredential';
import HostelRequest from './HostelRequest';
import StudentPickup from './StudentPickup';
import useParcelRequest from './useParcelRequest';

function StatusForm({ parcel, refresh }) {
  const [status, setStatus] = useState('');
  const [reason, setReason] = useState('');
  const [shelf, setShelf] = useState(parcel.shelf_location ?? '');
  const [exception, setException] = useState('');
  const [saving, setSaving] = useState(false);
  const request = useRef(null);
  useEffect(() => () => request.current?.abort(), []);

  const options = parcel.allowed_status_transitions ?? [];
  const payload = makeStatusUpdate(parcel, { status, reason, shelf, exception });

  async function submit(event) {
    event.preventDefault();
    if (request.current || !payload) return;
    if (!window.confirm(`Change ${parcel.tracking_number || 'this parcel'} to ${statusLabel(status)}?`)) return;

    const controller = new AbortController();
    request.current = controller;
    setSaving(true);
    try {
      await updateParcelStatus(parcel.id, payload, controller.signal);
      if (!controller.signal.aborted) refresh('Parcel status updated.');
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error.response?.status === 409) {
        refresh('The server rejected this transition. Review the refreshed parcel and choose an available status.', true);
      } else {
        refresh(parcelError(error, 'Could not confirm the update. Check the refreshed status before retrying.'), true);
      }
    } finally {
      if (!controller.signal.aborted) setSaving(false);
      request.current = null;
    }
  }

  return (
    <section aria-labelledby="parcel-update-title" className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <h2 id="parcel-update-title" className="text-lg font-bold">Update parcel status</h2>
      {options.length ? (
        <form onSubmit={submit} className="mt-4">
          <fieldset disabled={saving} className="grid gap-4">
            <label className="grid gap-1 text-sm font-semibold">
              New status
              <select className={controlClass} value={status} onChange={(event) => setStatus(event.target.value)} required>
                <option value="">Choose a status</option>
                {options.map((option) => <option key={option} value={option}>{statusLabel(option)}</option>)}
              </select>
            </label>
            <label className="grid gap-1 text-sm font-semibold">
              Shelf location
              <input className={controlClass} value={shelf} maxLength={64} onChange={(event) => setShelf(event.target.value)} />
              <span className="text-xs font-normal text-slate-600">Leave blank to keep the current shelf.</span>
            </label>
            <label className="grid gap-1 text-sm font-semibold">
              Reason for change
              <textarea className={controlClass} value={reason} minLength={3} maxLength={500} rows={2} required onChange={(event) => setReason(event.target.value)} />
            </label>
            {status === 'exception' && (
              <label className="grid gap-1 text-sm font-semibold">
                Exception reason (optional)
                <textarea className={controlClass} value={exception} maxLength={500} rows={2} onChange={(event) => setException(event.target.value)} />
                <span className="text-xs font-normal text-slate-600">The reason for change is used if this field is blank.</span>
              </label>
            )}
            <button className={`justify-self-start ${primaryClass}`} type="submit" disabled={!payload || saving}>{saving ? 'Saving…' : 'Review and save'}</button>
          </fieldset>
        </form>
      ) : <p className="mt-2 text-sm text-slate-600">No manual status changes are available.</p>}
    </section>
  );
}

function ParcelDetail({ id, scope, backTo }) {
  const [revision, setRevision] = useState(0);
  const [notice, setNotice] = useState(null);
  const load = useCallback((signal) => getParcel(id, signal), [id, revision]);
  const { loading, data: parcel, error } = useParcelRequest(load);

  const refreshStudentStatus = useCallback(() => setRevision(value => value + 1), []);

  function refresh(message, failed) {
    setNotice(message ? { message, failed } : null);
    setRevision((value) => value + 1);
  }

  return (
    <div className="mx-auto max-w-7xl space-y-5 px-4 py-8 sm:px-6 lg:px-8">
      <Link to={backTo} className={buttonClass}>
        <ArrowLeft aria-hidden="true" className="h-4 w-4" />
        {scope === 'student' ? 'My parcels' : 'Parcel inventory'}
      </Link>
      <h1 className="text-2xl font-extrabold">Parcel details</h1>
      {notice && (
        <p role={notice.failed ? 'alert' : 'status'} className={`rounded-xl p-3 text-sm ${notice.failed ? 'bg-amber-50 text-amber-900' : 'bg-emerald-50 text-emerald-900'}`}>
          {notice.message}
        </p>
      )}
      {loading && <p role="status" className="text-sm text-slate-600">Loading parcel details…</p>}
      {error && (
        <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
          <p role="alert" className="text-sm text-rose-800">{parcelError(error, 'Could not load parcel details.')}</p>
          <button type="button" className={buttonClass} onClick={() => refresh()}>Reload details</button>
        </div>
      )}
      {parcel && (
        <div className={`grid items-start gap-5 ${scope === 'staff' ? 'lg:grid-cols-[1.2fr_1fr]' : ''}`}>
          <section aria-labelledby="parcel-tracking" className="space-y-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 id="parcel-tracking" className="break-all text-xl font-bold">{parcel.tracking_number || 'Tracking number unavailable'}</h2>
              <ParcelStatusBadge status={parcel.status} />
            </div>
            <dl className="grid grid-cols-2 gap-4 text-sm">
              <div><dt className="font-semibold">Courier</dt><dd className="mt-1 break-words text-slate-700">{parcel.courier_partner}</dd></div>
              <div><dt className="font-semibold">Shelf</dt><dd className="mt-1 break-words text-slate-700">{shelfLabel(parcel, scope)}</dd></div>
              {scope === 'staff' && parcel.exception_reason && (
                <div className="col-span-2"><dt className="font-semibold">Exception reason</dt><dd className="mt-1 break-words text-slate-700">{parcel.exception_reason}</dd></div>
              )}
            </dl>
            <section aria-labelledby="parcel-timeline-title" className="border-t border-slate-200 pt-4">
              <h3 id="parcel-timeline-title" className="font-bold">Parcel timeline</h3>
              <p className="mt-1 text-sm text-slate-600">Timestamps shown in IST. Full status history is unavailable.</p>
              <ol className="mt-3 space-y-3 border-l-2 border-brand-200 pl-4 text-sm">
                {parcelEvents(parcel).map(({ label, timestamp }) => (
                  <li key={label}><span className="font-semibold">{label}</span><br /><time dateTime={timestamp}>{formatParcelDate(timestamp)}</time></li>
                ))}
              </ol>
            </section>
          </section>
          {scope === 'staff' && <StatusForm parcel={parcel} refresh={refresh} />}
          {scope === 'student' && parcel.status === 'ready_for_pickup' &&
            <StudentPickup id={parcel.id} onRefresh={refreshStudentStatus} />}
          {scope === 'student' && parcel.status === 'hostel_dispatch' && <HostelCredential id={parcel.id} onRefresh={refreshStudentStatus} />}
          {scope === 'student' && <HostelRequest id={parcel.id} onRefresh={refreshStudentStatus} />}
          {scope === 'student' && parcel.status === 'collected' &&
            <p role="status" className="text-sm font-semibold text-emerald-800">Parcel collected.</p>}
        </div>
      )}
    </div>
  );
}

export default function ParcelDetailPage({ scope, backTo }) {
  const { parcelId } = useParams();
  const { user } = useAuth();
  return <ParcelDetail key={`${user.id}:${parcelId}:${scope}`} id={parcelId} scope={scope} backTo={backTo} />;
}
