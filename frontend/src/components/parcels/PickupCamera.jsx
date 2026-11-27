import React, { useEffect, useRef, useState } from 'react';
import { scanCredential } from '../../services/pickupService';
import { stopCamera } from './pickupView';

export default function PickupCamera({ parcel, onResult }) {
  const video = useRef(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    let stream;
    let timer;
    const canvas = document.createElement('canvas');

    async function capture() {
      const preview = video.current;
      if (controller.signal.aborted || !preview) return;
      if (preview.videoWidth && preview.readyState >= 2) {
        const ratio = Math.min(1, 720 / Math.max(preview.videoWidth, preview.videoHeight));
        canvas.width = Math.round(preview.videoWidth * ratio);
        canvas.height = Math.round(preview.videoHeight * ratio);
        canvas.getContext('2d').drawImage(preview, 0, 0, canvas.width, canvas.height);
        const frame = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.85));
        if (frame && !controller.signal.aborted) {
          try {
            const result = await scanCredential(parcel, frame, controller.signal);
            if (result.status !== 204 && !controller.signal.aborted) { onResult(); return; }
          } catch (failure) {
            if (!controller.signal.aborted) onResult(failure);
            return;
          }
        }
      }
      if (!controller.signal.aborted) timer = setTimeout(capture, 750);
    }

    async function start() {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false });
        if (controller.signal.aborted) { stopCamera(stream); return; }
        video.current.srcObject = stream;
        await video.current.play();
        capture();
      } catch {
        stopCamera(stream);
        if (!controller.signal.aborted) setError('Camera unavailable. Enter the QR token manually.');
      }
    }
    start();
    return () => { controller.abort(); clearTimeout(timer); stopCamera(stream); };
  }, [parcel, onResult]);

  return <div>{error
    ? <p role="alert" className="text-sm text-rose-800">{error}</p>
    : <video ref={video} muted playsInline aria-label="QR scanner preview" className="max-h-72 w-full rounded-xl bg-slate-900" />}
  </div>;
}
