export const PARCEL_STATUSES = {
  received: ['Received', 'bg-slate-100 text-slate-800'],
  scanned: ['Scanned', 'bg-sky-100 text-sky-800'],
  verified: ['Verified', 'bg-indigo-100 text-indigo-800'],
  notified: ['Notified', 'bg-violet-100 text-violet-800'],
  ready_for_pickup: ['Ready for pickup', 'bg-emerald-100 text-emerald-800'],
  hostel_dispatch: ['Hostel dispatch', 'bg-amber-100 text-amber-800'],
  collected: ['Collected', 'bg-teal-100 text-teal-800'],
  delivered: ['Delivered', 'bg-teal-100 text-teal-800'],
  exception: ['Exception', 'bg-rose-100 text-rose-800'],
};

export const statusLabel = (status) => PARCEL_STATUSES[status]?.[0] ?? 'Unknown';

const campusDate = new Intl.DateTimeFormat('en-IN', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata',
});

export function formatParcelDate(value) {
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) ? campusDate.format(timestamp) : null;
}

export function parcelEvents(parcel) {
  return [
    { label: 'Received at hub', timestamp: parcel.received_at },
    { label: 'Last record update', timestamp: parcel.updated_at },
  ].filter(({ timestamp }) => formatParcelDate(timestamp));
}

export function shelfLabel(parcel, scope) {
  if (scope === 'student' && parcel.status !== 'ready_for_pickup') return '—';
  return parcel.shelf_location || '—';
}

export function makeStatusUpdate(parcel, { status, reason, shelf, exception }) {
  if (!parcel.allowed_status_transitions?.includes(status) || reason.trim().length < 3) return null;
  return {
    new_status: status,
    expected_status: parcel.status,
    reason: reason.trim(),
    shelf_location: shelf.trim() || null,
    exception_reason: status === 'exception' ? exception.trim() || null : null,
  };
}

export function parcelError(error, fallback) {
  switch (error.response?.status) {
    case 401: return 'Your session has expired. Sign in again to continue.';
    case 403: return 'You do not have access to this parcel view.';
    case 404: return 'This parcel could not be found.';
    default: return fallback;
  }
}
