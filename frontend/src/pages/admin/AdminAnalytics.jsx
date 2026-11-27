import React, { useCallback, useRef, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Link } from 'react-router-dom';
import useParcelRequest from '../../components/parcels/useParcelRequest';
import { buttonClass, controlClass, primaryClass } from '../../components/parcels/ParcelList';
import { formatParcelDate, PARCEL_STATUSES } from '../../components/parcels/parcelView';
import { exportReport, loadAnalytics } from '../../services/adminAnalytics';

const series = {
  volume: ['Parcel volume', 'Received', 'Completed'],
  status: ['Parcel statuses', 'Parcels'], courier: ['Couriers', 'Parcels'],
  hostel: ['Hostel distribution', 'Parcels'], method: ['Delivery methods', 'Parcels'],
  hours: ['Arrival and completion hours (IST)', 'Received', 'Completed'],
  notifications: ['Notification outcomes', 'Notifications'], ocr: ['OCR confidence', 'Scored parcels'],
  batches: ['Hostel batch outcomes', 'Batches'], runners: ['Runner performance', 'Delivered', 'Failed attempts'],
  exceptions: ['Exception trends', 'Exceptions', 'Failed attempts'], audit: ['Lifecycle audit summary', 'Events'],
};

const metricGroups = [
  ['Parcel flow', [['received','Received in range'], ['today','Received today'], ['pending','Pending pickup'],
    ['collected','Hub collections'], ['delivered','Hostel deliveries'], ['active_batches','Active batches'],
    ['exceptions','Current exceptions'], ['failed_deliveries','Failed delivery events']]],
  ['Performance', [['processing_minutes','Mean time to verification',' min'], ['pickup_wait_minutes','Mean time from ready to collection',' min'],
    ['ocr_confidence','Mean OCR confidence','%'], ['ocr_scored','Parcels with OCR confidence'], ['ocr_accuracy','Measured OCR accuracy']]],
  ['Notifications and directory', [['notifications','Notification records'], ['real_delivered','Real deliveries'], ['mock_receipts','Mock receipts'],
    ['students','Registered students'], ['runner_accounts','Runner accounts']]],
];

function campusRange(days) {
  const format = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata', dateStyle: 'short' });
  const now = Date.now();
  return { date_from: format.format(now - (days - 1) * 86400000), date_to: format.format(now) };
}

function Chart({ points, kind }) {
  const rows = points.filter(row => row.series === kind);
  const [, first, second] = series[kind];
  if (!rows.length) return <p className="text-sm text-slate-600">No records for this chart and filter.</p>;
  return <>
    <div className="h-72 min-w-0">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} accessibilityLayer>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="label" tick={{fontSize: 11}} minTickGap={20} />
          <YAxis allowDecimals={false} width={42} />
          <Tooltip /><Legend />
          <Bar dataKey="value" name={first} fill="#0369a1" isAnimationActive={false} />
          {second && <Bar dataKey="secondary" name={second} fill="#0f766e" isAnimationActive={false} />}
        </BarChart>
      </ResponsiveContainer>
    </div>
    <details><summary className="text-sm font-semibold">View chart data</summary>
      <ul className="max-h-72 overflow-auto text-sm">
        {rows.map(row => <li key={row.label}>{row.label} ? {first} {row.value}{second && (' ? ' + second + ' ' + row.secondary)}</li>)}
      </ul>
    </details>
  </>;
}

function Metric({ entry, value }) {
  const [key, label, unit = ''] = entry;
  const number = key === 'ocr_confidence' ? value * 100 : value;
  return <div className="rounded-xl border border-slate-200 p-3">
    <dt className="text-sm text-slate-600">{label}</dt>
    <dd className="mt-1 text-xl font-extrabold text-slate-900">{value == null ? 'Unavailable' : number.toLocaleString(undefined, {maximumFractionDigits: 1}) + unit}</dd>
  </div>;
}

export default function AdminAnalytics() {
  const [draft, setDraft] = useState(() => ({...campusRange(7), bucket: 'day'}));
  const [params, setParams] = useState(draft);
  const [preset, setPreset] = useState('7');
  const [kind, setKind] = useState('volume');
  const [report, setReport] = useState('parcels');
  const [busy, setBusy] = useState(false);
  const active = useRef(false);
  const [exportError, setExportError] = useState(false);
  const [revision, setRevision] = useState(0);
  const load = useCallback(signal => loadAnalytics(params, signal), [params, revision]);
  const { data, error, loading } = useParcelRequest(load);
  const set = (key, value) => setDraft(old => ({...old, [key]: value}));
  async function download() {
    if (active.current) return;
    active.current = true;
    setBusy(true); setExportError(false);
    try { await exportReport(report, params); }
    catch { setExportError(true); }
    finally { active.current = false; setBusy(false); }
  }
  const choices = (values) => Object.entries(values).map(([key,label]) => <option key={key} value={key}>{label}</option>);

  return <div className="mx-auto max-w-7xl space-y-6 px-4 py-8 sm:px-6">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><Link to="/admin" className="text-sm font-semibold text-brand-800">Admin overview</Link><h1 className="mt-1 text-3xl font-extrabold">Campus logistics analytics</h1></div>
      <button type="button" className={buttonClass} disabled={loading} onClick={() => setRevision(value => value + 1)}>Refresh</button>
    </div>
    <form className="grid gap-3 rounded-2xl border border-slate-200 bg-white p-5 sm:grid-cols-2 lg:grid-cols-4" onSubmit={event => {
      event.preventDefault(); setParams(Object.fromEntries(Object.entries(draft).filter(([,value]) => value)));
    }}>
      <label>Period<select className={controlClass} value={preset} onChange={e => {
        setPreset(e.target.value); if (e.target.value !== 'custom') setDraft({...draft, ...campusRange(Number(e.target.value))});
      }}>{choices({1:'Today',7:'Last 7 days',30:'Last 30 days',custom:'Custom'})}</select></label>
      {['date_from','date_to'].map((key,i) => <label key={key}>{i ? 'To (IST)' : 'From (IST)'}
        <input required type="date" className={controlClass} value={draft[key]} onChange={e => { setPreset('custom'); set(key,e.target.value); }} />
      </label>)}
      <label>Interval<select className={controlClass} value={draft.bucket} onChange={e => set('bucket',e.target.value)}>
        {choices({day:'Daily',week:'Weekly',month:'Monthly'})}</select></label>
      <label>Hostel<select className={controlClass} value={draft.hostel_id || ''} onChange={e => set('hostel_id',e.target.value)}>
        <option value="">All hostels</option>{data?.hostels.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>
      <label>Status<select className={controlClass} value={draft.status || ''} onChange={e => set('status',e.target.value)}>
        <option value="">All statuses</option>{choices(Object.fromEntries(Object.entries(PARCEL_STATUSES).map(([k,v]) => [k,v[0]])))}</select></label>
      <label>Courier<input className={controlClass} maxLength={80} value={draft.courier || ''} onChange={e => set('courier',e.target.value)} placeholder="Exact courier name" /></label>
      <label>Delivery method<select className={controlClass} value={draft.method || ''} onChange={e => set('method',e.target.value)}>
        <option value="">All methods</option>{choices({hub:'Central hub',hostel:'Hostel',undetermined:'Undetermined'})}</select></label>
      <button className={primaryClass} disabled={loading}>Apply filters</button>
    </form>
    {loading && <div role="status" className="rounded-xl border bg-white p-5">Loading analytics…<div className="mt-3 h-8 animate-pulse rounded bg-slate-100" /></div>}
    {error && <p role="alert" className="text-rose-800">Could not load analytics. Check the filter range or refresh.</p>}
    {data && <>
      <p className="text-sm text-slate-600">Updated {formatParcelDate(data.as_of)} IST · Directory counts reflect current registrations.</p>
      {metricGroups.map(([title, entries]) => <section key={title} className="space-y-3 rounded-2xl border bg-white p-5">
        <h2 className="font-bold">{title}</h2><dl className="grid grid-cols-2 gap-3 md:grid-cols-4">{entries.map(entry => <Metric key={entry[0]} entry={entry} value={data.metrics[entry[0]]} />)}</dl>
      </section>)}
      <section className="space-y-4 rounded-2xl border bg-white p-5">
        <label className="block max-w-xs font-semibold">Chart<select className={controlClass} value={kind} onChange={e => setKind(e.target.value)}>
          {choices(Object.fromEntries(Object.entries(series).map(([key,value]) => [key,value[0]])))}</select></label>
        <Chart points={data.points} kind={kind} />
      </section>
      <section className="space-y-3 rounded-2xl border bg-white p-5">
        <h2 className="font-bold">Export filtered report</h2>
        <div className="flex flex-wrap items-end gap-3"><label>Report<select className={controlClass} value={report} onChange={e => setReport(e.target.value)}>
          {choices({parcels:'Parcel summary',status:'Statuses',hostel:'Hostel delivery',batches:'Batches',runners:'Runners',notifications:'Notifications',exceptions:'Exceptions',audit:'Audit'})}
        </select></label><button type="button" className={buttonClass} disabled={busy} onClick={download}>{busy ? 'Downloading…' : 'Download CSV'}</button></div>
        {exportError && <p role="alert">CSV export failed.</p>}
      </section>
    </>}
  </div>;
}
