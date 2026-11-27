import React, { useEffect, useRef, useState } from 'react';
import { getParcel } from '../../services/parcelService';
import { issueCredentials } from '../../services/pickupService';
import { secondsRemaining } from './pickupView';
import { primaryClass } from './ParcelList';

export default function StudentPickup({ id, onRefresh }) {
  const [credential, setCredential] = useState(null);
  const [remaining, setRemaining] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const request = useRef(null);
  useEffect(() => {
    const clear = () => {
      request.current?.abort();
      setCredential(null);
      setBusy(false);
    };
    window.addEventListener('pagehide', clear);
    return () => {
      request.current?.abort();
      window.removeEventListener('pagehide', clear);
    };
  }, []);

  useEffect(() => {
    if (!credential) return;
    const tick = () => {
      const seconds = secondsRemaining(credential.expires_at);
      setRemaining(seconds);
      if (!seconds) {
        setCredential(null);
        setError('Pickup credentials expired.');
      }
    };
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [credential]);

  useEffect(() => {
    if (!credential) return;
    const controller = new AbortController();
    let timer;
    const check = async () => {
      try {
        const parcel = await getParcel(id, controller.signal);
        if (!controller.signal.aborted && parcel.status !== 'ready_for_pickup') {
          request.current?.abort();
          setCredential(null);
          onRefresh();
          return;
        }
      } catch (failure) {
        if (!controller.signal.aborted && [401, 403, 404].includes(failure.response?.status)) {
          request.current?.abort();
          setCredential(null);
          onRefresh();
          return;
        }
      }
      if (!controller.signal.aborted) timer = setTimeout(check, 5000);
    };
    timer = setTimeout(check, 5000);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [credential, id, onRefresh]);

  async function issue() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setCredential(null);
    setError('');
    try {
      const { data } = await issueCredentials(id, controller.signal);
      if (!controller.signal.aborted) setCredential(data);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(failure.response?.status === 429
          ? (failure.response.headers?.['retry-after']
            ? "A recent issuance may have succeeded. Wait " + failure.response.headers['retry-after'] + " seconds, then retry."
            : 'Ask hub staff for help with locked pickup credentials.')
          : 'Pickup credentials are unavailable. Refresh the parcel to check its status.');
      }
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return <section className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5">
    <h2 className="font-bold">Pickup credentials</h2>
    {credential && <div className="space-y-2">
      <p className="text-2xl font-bold tracking-widest"><span className="sr-only">Pickup OTP </span>{credential.otp}</p>
      <p className="text-sm">Expires in {Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, '0')}</p>
      {credential.qr_image
        ? <img src={credential.qr_image} width={240} height={240} alt="Pickup QR code" className="max-w-full" />
        : <p role="status" className="text-sm">QR image unavailable. Use the OTP or manual QR token.</p>}
      <details><summary className="text-sm font-semibold">Manual QR token</summary>
        <code className="break-all text-xs">{credential.qr_token}</code>
      </details>
    </div>}
    {error && <p role="alert" className="text-sm text-rose-800">{error}</p>}
    <div className="flex flex-wrap gap-3">
      <button type="button" className={primaryClass} disabled={busy} onClick={issue}>
        {busy ? 'Issuing…' : credential ? 'Regenerate credentials' : 'Show pickup credentials'}
      </button>
      <button type="button" className="text-sm font-semibold text-brand-800" onClick={onRefresh}>Refresh parcel status</button>
    </div>
  </section>;
}
