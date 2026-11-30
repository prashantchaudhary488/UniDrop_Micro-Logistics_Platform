import React, { useRef, useState } from 'react';
import { draftPreview } from './timetableDraft';
import api from '../../services/api';
import { OCR_UPLOAD_TIMEOUT_MS, scanTransportMessage } from '../../services/scanTransport';
import { buttonClass, controlClass, primaryClass } from './ParcelList';

const root = '/v1/students/me/schedule';
const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const blank = { day_of_week: '', subject_name: '', start_time: '', end_time: '', room_or_lab: '', faculty_name: '' };
const fields = Object.keys(blank);

export default function TimetableScanner({ lectures, onSaved }) {
  const [file, setFile] = useState(null);
  const [draft, setDraft] = useState(null);
  const [snapshot, setSnapshot] = useState(null);
  const [mode, setMode] = useState('merge');
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState('');
  const operation = useRef(false);
  const serial = useRef(0);

  function choose(candidate) {
    if (operation.current || !candidate) return;
    setDraft(null);
    setSnapshot(null);
    setFile(candidate.size <= 5 * 1024 * 1024 ? candidate : null);
    setMessage(candidate.size > 5 * 1024 * 1024 ? { error: true, text: 'Select a timetable of 5 MiB or less.' } : null);
  }

  async function run(action, work) {
    if (operation.current) return;
    operation.current = true;
    setBusy(action);
    setMessage(null);
    try { await work(); }
    catch (error) {
      const responses = { 409: 'The timetable changed or classes overlap. Review your timetable before trying again.',
        413: 'The file is too large.', 415: 'Choose a JPEG, PNG or PDF.',
        422: 'Review the class fields or choose a supported, readable timetable.',
        429: 'Scanning is busy. Try again shortly.', 504: 'Scanning timed out.' };
      setMessage({ error: true, text: (action === 'scan' && scanTransportMessage(error)) || responses[error.response?.status] || 'This operation is unavailable. Check your timetable before retrying.' });
      if (action === 'save') onSaved();
    } finally {
      operation.current = false;
      setBusy('');
    }
  }

  function scan() {
    run('scan', async () => {
      const preview = await api.get(root + '/import');
      const body = new FormData();
      body.append('file', file);
      const { data } = await api.post(root + '/scan', body, { headers: { 'Content-Type': undefined }, timeout: OCR_UPLOAD_TIMEOUT_MS.timetable });
      setSnapshot(preview.data);
      setDraft(data.entries.map(entry => ({ ...entry, key: ++serial.current })));
    });
  }

  const classes = (draft || []).map(row => Object.fromEntries(fields.map(field => [
    field, typeof row[field] === 'string' ? row[field].trim() : row[field],
  ])));
  const { errors, skipped } = draftPreview(classes, lectures, mode);

  function save() {
    if (!snapshot || !classes.length || errors.some(Boolean)) return;
    if (!window.confirm(mode === 'replace'
      ? `Replace all ${snapshot.existing} active classes with ${classes.length} reviewed classes?`
      : 'Merge these reviewed classes into your timetable?')) return;
    run('save', async () => {
      const { data } = await api.post(root + '/import', { mode, revision: snapshot.revision, confirmed: true, classes });
      setDraft(null);
      setFile(null);
      setSnapshot(null);
      setMessage({ text: `Saved ${data.added}, skipped ${data.skipped}, replaced ${data.replaced}.` });
      onSaved();
    });
  }

  return <section aria-labelledby="timetable-scanner" className="space-y-3 rounded-xl border border-slate-200 p-4">
    <h3 id="timetable-scanner" className="font-bold">AI Timetable Scanner</h3>
    <p className="text-sm text-slate-600">Upload a JPEG, PNG or PDF, then review each class before saving.</p>
    <div className="rounded-lg border border-dashed p-3"
      onDragOver={event => event.preventDefault()}
      onDrop={event => { event.preventDefault(); choose(event.dataTransfer.files[0]); }}>
      <label>Drop a timetable here or choose a file
        <input className="block max-w-full" type="file" accept="image/jpeg,image/png,application/pdf" disabled={Boolean(busy)}
          onChange={event => { choose(event.target.files[0]); event.target.value = ''; }} />
      </label>
      {file && <p className="break-all text-sm">{file.name}</p>}
    </div>
    <button type="button" className={buttonClass} disabled={!file || Boolean(busy)} onClick={scan}>Scan timetable</button>
    {busy && <p role="status">{busy === 'scan' ? 'Extracting classes…' : 'Saving reviewed classes…'}</p>}
    {message && <p role={message.error ? 'alert' : 'status'}>{message.text}</p>}
    {draft && <div className="space-y-3">
      {!draft.length && <p>No classes were recognized. Add missing classes or choose a clearer file.</p>}
      {draft.map((row, index) => <fieldset key={row.key} disabled={Boolean(busy)} className="grid gap-2 rounded-lg border p-3 sm:grid-cols-2">
        <legend className="font-semibold">Class {index + 1} · {row.review_status === 'incomplete' ? 'Needs correction' : 'Review'}</legend>
        {fields.map(field => {
          const change = value => setDraft(previous => previous.map(item => item.key === row.key ? { ...item, [field]: value } : item));
          const label = { day_of_week: 'Weekday', subject_name: 'Subject', start_time: 'Start time', end_time: 'End time',
            room_or_lab: 'Classroom', faculty_name: 'Faculty' }[field];
          return <label key={field}>{label}{field === 'day_of_week' ?
            <select className={controlClass} value={row[field] ?? ''} onChange={event => change(Number(event.target.value))}>
              <option value="">Choose weekday</option>
              {days.map((day, i) => <option key={day} value={i + 1}>{day}</option>)}
            </select> :
            <input className={controlClass} type={field.endsWith('_time') ? 'time' : 'text'} step="1"
              maxLength={field === 'subject_name' ? 120 : 100} value={row[field] ?? ''} onChange={event => change(event.target.value)} />}
          </label>;
        })}
        {row.warnings?.length > 0 && <p className="text-sm text-amber-800">From scan: {row.warnings.join(' ')}</p>}
        {errors[index] && <p className="text-sm text-rose-700">{errors[index]}</p>}
        <button type="button" className={buttonClass} onClick={() => setDraft(previous => previous.filter(item => item.key !== row.key))}>Remove class</button>
      </fieldset>)}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={buttonClass} disabled={Boolean(busy) || draft.length >= 100}
          onClick={() => setDraft([...draft, { ...blank, key: ++serial.current }])}>Add missing class</button>
        <label>Import mode<select className={controlClass} value={mode} disabled={Boolean(busy)} onChange={event => setMode(event.target.value)}>
          <option value="merge">Merge</option><option value="replace">Replace</option>
        </select></label>
      </div>
      <p className="text-sm">Preview: {classes.length - skipped - errors.filter(Boolean).length} to add, {skipped} to skip,
        {' '}{mode === 'replace' ? snapshot.existing : 0} to replace.</p>
      <button type="button" className={primaryClass} disabled={Boolean(busy) || !classes.length || errors.some(Boolean)} onClick={save}>Confirm and save</button>
      <button type="button" className={buttonClass + ' ml-2'} disabled={Boolean(busy)} onClick={() => {
        setDraft(null); setFile(null); setSnapshot(null); setMessage(null);
      }}>Cancel import</button>
    </div>}
  </section>;
}
