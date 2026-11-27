import React, { useState, useEffect, useCallback } from 'react';
import { CheckCircle2, XCircle, RefreshCw, Activity } from 'lucide-react';
import { checkBackendHealth } from '../../services/api';

export default function BackendStatusBadge({ onStatusUpdate }) {
  const [status, setStatus] = useState({
    loading: true,
    connected: false,
    data: null,
    latencyMs: null,
    error: null,
  });

  const verifyHealth = useCallback(async () => {
    setStatus((prev) => ({ ...prev, loading: true }));
    const result = await checkBackendHealth();
    setStatus({
      loading: false,
      connected: result.connected,
      data: result.data,
      latencyMs: result.latencyMs,
      error: result.error,
    });
    if (onStatusUpdate) {
      onStatusUpdate(result);
    }
  }, [onStatusUpdate]);

  useEffect(() => {
    verifyHealth();
    // Poll every 30 seconds
    const interval = setInterval(verifyHealth, 30000);
    return () => clearInterval(interval);
  }, [verifyHealth]);

  if (status.loading && !status.data) {
    return (
      <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-slate-100 text-slate-600 text-xs font-medium border border-slate-200">
        <RefreshCw className="w-3.5 h-3.5 animate-spin text-slate-500" />
        <span>Connecting to API...</span>
      </div>
    );
  }

  return (
    <div className="inline-flex items-center gap-2">
      {status.connected ? (
        <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-emerald-50 text-emerald-800 text-xs font-semibold border border-emerald-200 shadow-sm">
          <span className="relative flex h-2 w-2">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
            <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
          </span>
          <span className="hidden sm:inline">Backend:</span>
          <span>Online</span>
          <span className="text-emerald-600 font-mono text-[11px] bg-emerald-100 px-1.5 py-0.5 rounded">
            {status.latencyMs}ms
          </span>
        </div>
      ) : (
        <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-rose-50 text-rose-800 text-xs font-semibold border border-rose-200 shadow-sm">
          <span className="relative inline-flex rounded-full h-2 w-2 bg-rose-500"></span>
          <span className="hidden sm:inline">Backend:</span>
          <span>Disconnected</span>
        </div>
      )}

      <button
        type="button"
        onClick={verifyHealth}
        disabled={status.loading}
        title="Re-check backend API status"
        className="p-1.5 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded-md transition-colors"
      >
        <RefreshCw className={`w-3.5 h-3.5 ${status.loading ? 'animate-spin text-brand-600' : ''}`} />
      </button>
    </div>
  );
}
