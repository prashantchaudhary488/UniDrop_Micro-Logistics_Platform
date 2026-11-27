import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import useParcelRequest from '../../components/parcels/useParcelRequest';
import { buttonClass, controlClass, primaryClass } from '../../components/parcels/ParcelList';
import { formatParcelDate } from '../../components/parcels/parcelView';
import { loadDirectory, saveDirectory } from '../../services/adminAnalytics';

const kinds = {students:'Students',users:'Users and roles',hostels:'Hostel blocks',schedules:'Class schedules',audit:'Parcel audit'};
const size = 20;

export default function AdminDirectory() {
  const [search] = useSearchParams();
  const [kind, setKind] = useState(() => search.get('view') === 'audit' ? 'audit' : 'students');
  const [draft, setDraft] = useState('');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [editor, setEditor] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const request = useRef(null);
  useEffect(() => () => request.current?.abort(), []);
  const load = useCallback(signal => loadDirectory(kind, { query, page, size }, signal), [kind, query, page, revision]);
  const { data, loading, error } = useParcelRequest(load);

  async function save(event) {
    event.preventDefault();
    if (request.current || !editor) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true); setNotice(null);
    try {
      await saveDirectory(kind, editor.id, editor.body, controller.signal);
      if (!controller.signal.aborted) { setEditor(null); setRevision(v => v + 1); setNotice({text:'Directory updated.'}); }
    } catch {
      if (!controller.signal.aborted) setNotice({text:'Could not save directory changes.', error:true});
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return <div className="mx-auto max-w-5xl space-y-5 px-4 py-8 sm:px-6">
    <Link to="/admin" className="text-sm font-semibold text-brand-800">Admin overview</Link>
    <h1 className="text-2xl font-extrabold">Campus directory and audit</h1>
    <form className="grid items-end gap-3 rounded-2xl border bg-white p-5 sm:grid-cols-[1fr_2fr_auto]" onSubmit={event => {
      event.preventDefault(); setQuery(draft.trim()); setPage(1); setEditor(null);
    }}>
      <label>View<select className={controlClass} value={kind} disabled={busy} onChange={e => {
        setKind(e.target.value); setDraft(''); setQuery(''); setPage(1); setEditor(null); setNotice(null);
      }}>{Object.entries(kinds).map(([key,label]) => <option value={key} key={key}>{label}</option>)}</select></label>
      <label>Search<input className={controlClass} maxLength={100} value={draft} onChange={e => setDraft(e.target.value)} /></label>
      <button className={primaryClass} disabled={busy}>Search</button>
    </form>
    {loading && <p role="status">Loading directory…</p>}
    {error && <p role="alert">Could not load this directory view.</p>}
    {notice && <p role={notice.error ? 'alert' : 'status'}>{notice.text}</p>}
    {data && <section className="space-y-3 rounded-2xl border bg-white p-5">
      <h2 className="font-bold">{kinds[kind]} · {data.total} records</h2>
      {data.items.length === 0 && <p>No records match this search.</p>}
      <ul className="divide-y divide-slate-100">
        {data.items.map(row => <li key={row.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
          <div className="min-w-0"><p className="break-words font-semibold">{row.label}</p>
            {row.happened && <p className="text-sm">{formatParcelDate(row.happened)}</p>}
            <dl className="flex flex-wrap gap-2 text-sm text-slate-700">
              {Object.entries(row.detail).map(([key,value]) => <div key={key} className="flex flex-wrap gap-1">
                <dt className="font-semibold">{key.replaceAll('_',' ')}</dt>
                <dd className="break-all">{value == null ? '—' : typeof value === 'boolean' ? value ? 'Yes' : 'No' : value}</dd>
              </div>)}
            </dl>
          </div>
          {(kind === 'students' || kind === 'hostels') && <button type="button" className={buttonClass} disabled={busy}
            onClick={() => setEditor({id:row.id,label:row.label,body:kind === 'students'
              ? {hostel_id:row.detail.hostel_id || '',room:row.detail.room || ''}
              : {delivery_point:row.detail.delivery_point || ''}})}>Edit</button>}
        </li>)}
      </ul>
      <nav aria-label="Directory pages" className="flex flex-wrap gap-3">
        <button className={buttonClass} type="button" disabled={page === 1 || busy} onClick={() => { setEditor(null); setPage(v => v - 1); }}>Previous</button>
        <button className={buttonClass} type="button" disabled={page * size >= data.total || busy} onClick={() => { setEditor(null); setPage(v => v + 1); }}>Next</button>
      </nav>
    </section>}
    {editor && <form onSubmit={save} className="space-y-3 rounded-2xl border bg-white p-5">
      <h2 className="font-bold">Edit · {editor.label}</h2>
      <fieldset disabled={busy} className="space-y-3">
        {Object.entries(editor.body).map(([key,value]) => <label key={key} className="block">{key.replaceAll('_',' ')}
          <input required className={controlClass} value={value} maxLength={{hostel_id:36,room:32,delivery_point:120}[key]}
            onChange={e => setEditor({...editor,body:{...editor.body,[key]:e.target.value}})} /></label>)}
        <div className="flex flex-wrap gap-2"><button className={primaryClass}>{busy ? 'Saving…' : 'Save changes'}</button>
          <button className={buttonClass} type="button" onClick={() => setEditor(null)}>Cancel</button></div>
      </fieldset>
    </form>}
  </div>;
}
