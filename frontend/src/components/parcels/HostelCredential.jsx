import React, { useEffect, useRef, useState } from 'react';
import api from '../../services/api';
import { primaryClass } from './ParcelList';

export default function HostelCredential({ id, onRefresh }) {
  const [credential, setCredential] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const request = useRef(null);
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (!credential) return;
    const timeout = setTimeout(() => { setCredential(null); setMessage('Hostel code expired.'); },
      Math.max(0, Date.parse(credential.expires_at) - Date.now()));
    const clear = () => { setCredential(null); request.current?.abort(); };
    window.addEventListener('pagehide', clear);
    return () => { clearTimeout(timeout); window.removeEventListener('pagehide', clear); };
  }, [credential]);
  async function issue() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setCredential(null);
    setMessage('');
    try {
      const response = await api.post('/v1/hostel/deliveries/' + id + '/credential', null, { signal: controller.signal });
      if (!controller.signal.aborted) setCredential(response.data);
    } catch (failure) {
      if (!controller.signal.aborted) setMessage(failure.response?.status === 429
        ? 'Wait before requesting a new hostel code.' : 'Hostel code unavailable. Refresh delivery status.');
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
    <h2 className="font-bold">Hostel handover</h2>
    <p className="text-sm">Show this code only to your assigned runner at handover.</p>
    {credential && <p className="text-xl font-bold tracking-wider">{credential.otp}</p>}
    {message && <p role="status">{message}</p>}
    <button className={primaryClass} type="button" disabled={busy} onClick={issue}>{busy ? 'Issuing…' : 'Issue hostel code'}</button>
    <button className="ml-3 text-sm" type="button" onClick={onRefresh}>Refresh delivery status</button>
  </section>;
}
