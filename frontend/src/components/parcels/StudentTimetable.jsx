import React, { useCallback, useRef, useState } from 'react';
import api from '../../services/api';
import TimetableScanner from './TimetableScanner';
import { timetable } from '../../services/pickupService';
import useParcelRequest from './useParcelRequest';
import { formatParcelDate } from './parcelView';
import { buttonClass, controlClass, primaryClass } from './ParcelList';

const route = '/v1/students/me/schedule';
const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const blank = { subject_name: '', day_of_week: 1, start_time: '', end_time: '', room_or_lab: '', faculty_name: '' };

function seconds(time) {
  const [hour, minute, second = 0] = time.split(':').map(Number);
  return hour * 3600 + minute * 60 + second;
}

function scheduleByDay(lectures) {
  return days.map((_, index) => lectures.filter(row => row.day_of_week === index + 1)
    .sort((a, b) => seconds(a.start_time) - seconds(b.start_time)));
}

export default function StudentTimetable() {
  const [revision, setRevision] = useState(0);
  const [filter, setFilter] = useState('');
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const inFlight = useRef(false);
  const load = useCallback(signal => timetable(signal), [revision]);
  const { data, loading, error } = useParcelRequest(load);
  const today = new Intl.DateTimeFormat('en', { timeZone: 'Asia/Kolkata', weekday: 'long' }).format(new Date());
  const week = scheduleByDay(data?.lectures || []);

  async function save(event, removing) {
    event?.preventDefault();
    if (inFlight.current) return;
    if (removing && !window.confirm('Delete this class from your weekly timetable?')) return;
    setNotice(null);
    if (!removing) {
      const start = seconds(form.start_time);
      const end = seconds(form.end_time);
      if (!form.subject_name.trim() || !form.start_time || !form.end_time || end <= start) {
        setNotice({ error: true, text: 'Enter a subject and an end time after the start time.' });
        return;
      }
      if (week[form.day_of_week - 1].some(row => row.id !== form.id &&
          start < seconds(row.end_time) && end > seconds(row.start_time))) {
        setNotice({ error: true, text: 'This class overlaps another class on the same day.' });
        return;
      }
    }
    inFlight.current = true;
    setBusy(true);
    try {
      const selected = removing || form;
      const { id, ...fields } = selected;
      if (removing) await api.delete(route + '/' + id);
      else if (id) await api.put(route + '/' + id, fields);
      else await api.post(route, fields);
      setForm(null);
      setNotice({ text: removing ? 'Class deleted.' : 'Class saved.' });
      setRevision(value => value + 1);
    } catch (failure) {
      const code = failure.response?.status;
      setNotice({ error: true, text: code === 409 ? 'This class overlaps another class or a concurrent edit. Review the refreshed timetable.'
        : code === 404 ? 'This class is no longer available.' : 'Unable to save the timetable. Review it before retrying.' });
      setRevision(value => value + 1);
    } finally {
      setBusy(false);
      inFlight.current = false;
    }
  }

  function edit(row) {
    const fields = Object.fromEntries(Object.keys(blank).map(key => [key, row[key] ?? '']));
    setForm({ ...fields, id: row.id });
    setNotice(null);
  }

  function field(key, value) {
    setForm(current => ({ ...current, [key]: value }));
  }

  return <section aria-labelledby="timetable-title" className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-6">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 id="timetable-title" className="text-xl font-bold">My Timetable</h2>
        <p className="text-sm text-slate-600">Weekly classes · Asia/Kolkata</p>
      </div>
      <button type="button" className={primaryClass} disabled={busy || !data} onClick={() => {
        setForm({ ...blank, day_of_week: filter ? Number(filter) : days.indexOf(today) + 1 });
        setNotice(null);
      }}>Add Class</button>
    </div>
    {loading && <p role="status">Loading timetable…</p>}
    {error && <div role="alert">Timetable is unavailable. <button className={buttonClass} onClick={() => setRevision(value => value + 1)}>Retry</button></div>}
    {notice && <p role={notice.error ? 'alert' : 'status'}>{notice.text}</p>}
    {data && <p className="rounded-xl bg-brand-50 p-3 text-sm">
      {data.window.starts_at ? <>Next class-free pickup window: <strong>{formatParcelDate(data.window.starts_at)} – {formatParcelDate(data.window.ends_at)}</strong></>
        : 'No class-free pickup window is available from the current timetable.'}
    </p>}
    {form && <form className="grid gap-3 rounded-xl border border-slate-200 p-4 sm:grid-cols-2" onSubmit={save}>
      <label>Subject<input className={controlClass} required maxLength={120} value={form.subject_name}
        onChange={event => field('subject_name', event.target.value)} /></label>
      <label>Day<select className={controlClass} value={form.day_of_week}
        onChange={event => field('day_of_week', Number(event.target.value))}>
        {days.map((day, index) => <option key={day} value={index + 1}>{day}</option>)}
      </select></label>
      {['start_time', 'end_time'].map((key, index) => <label key={key}>{index ? 'End time' : 'Start time'}
        <input className={controlClass} type="time" step="1" required value={form[key]} onChange={event => field(key, event.target.value)} />
      </label>)}
      {['room_or_lab', 'faculty_name'].map((key, index) => <label key={key}>{index ? 'Faculty (optional)' : 'Classroom (optional)'}
        <input className={controlClass} maxLength={100} value={form[key]} onChange={event => field(key, event.target.value)} />
      </label>)}
      <div className="flex flex-wrap gap-2">
        <button className={primaryClass} disabled={busy || !data}>{busy ? 'Saving…' : 'Save class'}</button>
        <button type="button" className={buttonClass} disabled={busy} onClick={() => setForm(null)}>Close</button>
      </div>
    </form>}
    <TimetableScanner lectures={data?.lectures || []} onSaved={() => setRevision(value => value + 1)} />
    {data && <>
      <label className="block max-w-xs text-sm">Filter by weekday
        <select className={controlClass} value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="">All weekdays</option>
          {days.map((day, index) => <option key={day} value={index + 1}>{day}</option>)}
        </select>
      </label>
      {!data.lectures.length && <p>No classes yet. Add your first class to start your weekly timetable.</p>}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {week.map((rows, index) => {
          if (filter && Number(filter) !== index + 1) return null;
          const day = days[index];
          let previousEnd = null;
          return <article key={day} className={'min-w-0 rounded-xl border p-3 ' + (day === today ? 'border-brand-300 bg-brand-50' : 'border-slate-200')}>
            <h3 className="font-bold">{day}{day === today && <span className="ml-2 text-xs text-brand-800">Today</span>}</h3>
            {!rows.length && <p className="text-sm text-slate-600">No classes</p>}
            <ul className="space-y-2">
              {rows.map((row, position) => {
                const freeFrom = previousEnd && seconds(previousEnd) < seconds(row.start_time) ? previousEnd : null;
                if (!previousEnd || seconds(previousEnd) < seconds(row.end_time)) previousEnd = row.end_time;
                return <li key={row.id || position}>
                  {freeFrom && <p className="my-1 text-xs text-brand-800">Free {freeFrom.slice(0, 5)}–{row.start_time.slice(0, 5)}</p>}
                  <div className="rounded-lg bg-slate-50 p-2 text-sm">
                    <strong className="break-words">{row.subject_name}</strong>
                    <p>{row.start_time.slice(0, 5)}–{row.end_time.slice(0, 5)}</p>
                    {row.room_or_lab && <p className="break-words">{row.room_or_lab}</p>}
                    {row.faculty_name && <p className="break-words">{row.faculty_name}</p>}
                    {row.id && <div className="mt-2 flex flex-wrap gap-2">
                      <button type="button" className={buttonClass} disabled={busy} onClick={() => edit(row)}>Edit</button>
                      <button type="button" className={buttonClass} disabled={busy} onClick={() => save(null, row)}>Delete</button>
                    </div>}
                  </div>
                </li>;
              })}
            </ul>
          </article>;
        })}
      </div>
    </>}
  </section>;
}
