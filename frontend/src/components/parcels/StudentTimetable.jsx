import React from 'react';
import { timetable } from '../../services/pickupService';
import useParcelRequest from './useParcelRequest';
import { formatParcelDate } from './parcelView';

const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

export default function StudentTimetable() {
  const { data, error, loading } = useParcelRequest(timetable);
  return <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
    <h2 className="text-lg font-bold">Class timetable</h2>
    {loading && <p role="status">Loading timetable…</p>}
    {error && <p role="alert">Timetable is unavailable.</p>}
    {data && (data.availability.has_timetable ? <>
      <p>{data.availability.in_class ? 'Class in progress' : 'No class in progress'}</p>
      <p className="text-sm text-slate-600">Next available slot (IST) {formatParcelDate(data.availability.next_available_slot) || 'Unavailable'}</p>
      <ul className="grid gap-2 sm:grid-cols-2">
        {data.lectures.map((row, index) => <li key={index} className="rounded-xl bg-slate-50 p-3 text-sm">
          <strong>{row.subject_name}</strong>
          <p>{days[row.day_of_week - 1]} · {row.start_time.slice(0, 5)}–{row.end_time.slice(0, 5)} {row.room_or_lab && '· ' + row.room_or_lab}</p>
        </li>)}
      </ul>
    </> : <p>No active timetable is available.</p>)}
  </section>;
}
