import React, { useCallback, useState } from 'react';
import { Link } from 'react-router-dom';
import { Package, ArrowRight } from 'lucide-react';
import { listParcels } from '../../services/parcelService';
import { formatParcelDate, parcelError, PARCEL_STATUSES, shelfLabel } from './parcelView';
import useParcelRequest from './useParcelRequest';

export const controlClass = 'min-h-10 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600';
export const buttonClass = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50';
export const primaryClass = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-brand-700 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-800 disabled:cursor-not-allowed disabled:opacity-50';

export function ParcelStatusBadge({ status }) {
  const [label, color] = PARCEL_STATUSES[status] ?? ['Unknown', 'bg-slate-100 text-slate-800'];
  return <span className={`inline-flex w-fit rounded-full px-2.5 py-1 text-xs font-bold ${color}`}>{label}</span>;
}

const SORTS = [
  ['received_at.desc', 'Newest received'],
  ['received_at.asc', 'Oldest received'],
  ['updated_at.desc', 'Recently updated'],
  ['tracking_number.asc', 'Tracking number A–Z'],
  ['status.asc', 'Status A–Z'],
];

export default function ParcelList({ scope, detailBase }) {
  const [draft, setDraft] = useState('');
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [sort, setSort] = useState(SORTS[0][0]);
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [sortBy, sortOrder] = sort.split('.');
  const request = useCallback((signal) => listParcels(scope, {
    page, page_size: 20, search: search || undefined, status: status || undefined,
    sort_by: sortBy, sort_order: sortOrder,
  }, signal), [scope, page, search, status, sortBy, sortOrder, revision]);
  const { data, error, loading } = useParcelRequest(request);

  function submitSearch(event) {
    event.preventDefault();
    setPage(1);
    setSearch(draft.trim());
    setRevision((value) => value + 1);
  }

  return (
    <section id="my-parcels" aria-labelledby="parcel-list-title" className="scroll-mt-28 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="parcel-list-title" className="flex items-center gap-2 text-xl font-extrabold text-slate-900">
          <Package aria-hidden="true" className="h-5 w-5 text-brand-600" />
          {scope === 'student' ? 'My parcels' : 'Parcel inventory'}
        </h2>
        {data && <span className="text-sm text-slate-600">{data.total} {data.total === 1 ? 'parcel' : 'parcels'}</span>}
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-[2fr_1fr_1fr]">
          <form onSubmit={submitSearch} className="md:col-span-2 xl:col-span-1">
            <label htmlFor="parcel-search" className="mb-1 block text-sm font-semibold">Tracking number</label>
            <div className="flex gap-2">
              <input id="parcel-search" type="search" maxLength={64} value={draft}
                onChange={(event) => setDraft(event.target.value)} className={controlClass} />
              <button type="submit" className={primaryClass}>Search</button>
            </div>
          </form>
          <label className="text-sm font-semibold">
            Status
            <select className={`mt-1 ${controlClass}`} value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
              <option value="">All statuses</option>
              {Object.entries(PARCEL_STATUSES).map(([value, [label]]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label className="text-sm font-semibold">
            Sort by
            <select className={`mt-1 ${controlClass}`} value={sort} onChange={(event) => { setSort(event.target.value); setPage(1); }}>
              {SORTS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
        </div>
      </div>

      <div aria-busy={loading || undefined} className="rounded-2xl border border-slate-200 bg-white shadow-sm">
        {loading && <p role="status" className="p-6 text-sm text-slate-600">Loading parcels…</p>}
        {error && (
          <div className="space-y-3 p-6">
            <p role="alert" className="text-sm text-rose-800">{parcelError(error, 'Could not load parcels.')}</p>
            <button type="button" className={buttonClass} onClick={() => { setPage(1); setRevision((value) => value + 1); }}>Reload parcels</button>
          </div>
        )}
        {data && (
          <>
            {data.items.length ? (
              <>
                <div aria-hidden="true" className="hidden grid-cols-[1.4fr_1fr_1.1fr_1.1fr_0.8fr] gap-4 border-b border-slate-200 px-5 py-3 text-xs font-semibold text-slate-600 md:grid">
                  <span>Tracking number</span><span>Courier</span><span>Status</span><span>Received (IST)</span><span>Shelf</span>
                </div>
                <ul aria-label="Parcel results" className="divide-y divide-slate-100">
                  {data.items.map((parcel) => (
                    <li key={parcel.id}>
                      <Link to={`${detailBase}/${parcel.id}`} className="grid gap-x-4 gap-y-2 px-4 py-4 hover:bg-brand-50/60 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-600 sm:px-5 md:grid-cols-[1.4fr_1fr_1.1fr_1.1fr_0.8fr] md:items-center">
                        <span className="flex items-center gap-2 break-all text-sm font-bold text-brand-800">
                          {parcel.tracking_number || 'Parcel details'} <ArrowRight aria-hidden="true" className="h-4 w-4 shrink-0" />
                        </span>
                        <span className="break-words text-sm text-slate-700"><span className="font-semibold md:sr-only">Courier: </span>{parcel.courier_partner}</span>
                        <span><span className="sr-only">Status: </span><ParcelStatusBadge status={parcel.status} /></span>
                        <span className="text-sm text-slate-700"><span className="font-semibold md:sr-only">Received (IST): </span>{formatParcelDate(parcel.received_at) || '—'}</span>
                        <span className="break-words text-sm text-slate-700"><span className="font-semibold md:sr-only">Shelf: </span>{shelfLabel(parcel, scope)}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p role="status" className="p-6 text-sm text-slate-600">{search || status ? 'No parcels match your filters.' : 'No parcels to show yet.'}</p>
            )}
            {(data.total_pages > 1 || page > 1) && (
              <nav aria-label="Parcel pages" className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 p-4">
                <button type="button" className={buttonClass} disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>Previous</button>
                <span className="text-sm text-slate-600">Page {data.page} of {data.total_pages || 1}</span>
                <button type="button" className={buttonClass} disabled={page >= data.total_pages} onClick={() => setPage((value) => value + 1)}>Next</button>
              </nav>
            )}
          </>
        )}
      </div>
    </section>
  );
}
