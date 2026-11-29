import PaymentArrivals from '../../components/parcels/PaymentArrivals';
import ExpectedParcels from '../../components/parcels/ExpectedParcels';
import React, { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import NotificationHistory from '../../components/parcels/NotificationHistory';
import StudentTimetable from '../../components/parcels/StudentTimetable';
import ParcelList from '../../components/parcels/ParcelList';
import { MapPin, ShieldCheck } from 'lucide-react';

export default function StudentDashboard() {
  const { user, role } = useAuth();
  const location = useLocation();
  useEffect(() => {
    if (location.hash === '#my-parcels') document.getElementById('my-parcels')?.scrollIntoView({ block: 'start' });
  }, [location]);

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
      {/* Student Profile Header */}
      <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-4">
          <div className="w-14 h-14 shrink-0 rounded-2xl bg-gradient-to-tr from-brand-600 to-sky-500 text-white flex items-center justify-center font-bold text-xl shadow-md shadow-brand-500/20">
            {user?.full_name ? user.full_name[0] : 'S'}
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-extrabold text-slate-900">{user?.full_name || 'Student Recipient'}</h1>
              <span className="px-2 py-0.5 rounded-full bg-brand-100 text-brand-800 text-[10px] font-bold uppercase tracking-wider">
                Student
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 mt-1 font-medium">
              <span>Roll No: <strong className="text-slate-700">{user?.roll_number || 'Not available'}</strong></span>
              <span>•</span>
              <span className="flex items-center gap-1">
                <MapPin className="w-3.5 h-3.5 text-brand-500" />
                {user?.hostel_block || 'Hostel not assigned'} • Room {user?.room_number || 'Not assigned'}
              </span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs font-semibold px-3 py-1.5 rounded-xl bg-emerald-50 text-emerald-800 border border-emerald-200">
          <ShieldCheck className="w-4 h-4 text-emerald-600" />
          <span>{user?.student_id ? 'Student Profile Linked' : 'Student Profile Not Linked'}</span>
        </div>
      </div>

      {role === 'student' && <ParcelList key={user.id} scope="student" detailBase="/student/parcels" />}
      {role === 'student' && <ExpectedParcels key={user.id} />}
      {role === 'student' && <PaymentArrivals key={user.id} />}

      {role === 'student' && <React.Fragment key={user.id}>
        <StudentTimetable />
        <NotificationHistory />
      </React.Fragment>}
    </div>
  );
}
