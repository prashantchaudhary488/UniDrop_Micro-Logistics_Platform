import PaymentArrivals from '../../components/parcels/PaymentArrivals';
import ExpectedParcels from '../../components/parcels/ExpectedParcels';
import React, { useState, useEffect } from 'react';
import DashboardActions from '../../components/layout/DashboardActions';
import { useAuth } from '../../context/AuthContext';
import NotificationHistory from '../../components/parcels/NotificationHistory';
import authService from '../../services/authService';
import { Package, BarChart3, Users, FileText, Database, ShieldAlert, CheckCircle2, RefreshCw, ScanLine, CheckSquare, Truck } from 'lucide-react';

const actions = [
  [Package, 'Parcel management', 'Find parcels, review exceptions and manage pickup shelves.', '/admin/parcels', 'Manage parcels'],
  [ScanLine, 'Label scanner', 'Extract shipping details and review student matches.', '/scan', 'Launch scanner'],
  [CheckSquare, 'Pickup verification', 'Verify an OTP or QR code when a student collects a parcel.', '/hub/pickup', 'Open Pickup Desk'],
  [Truck, 'Hostel dispatch', 'Prepare hostel batches, assign runners and track returns.', '/hostel/dispatch', 'Manage Hostel Batches'],
  [BarChart3, 'Parcel analytics', 'Review parcel volumes, statuses and operational trends.', '/admin/analytics', 'Open analytics'],
  [Users, 'Student directory', 'Review student records, hostel assignments and class schedules.', '/admin/directory', 'Manage directory'],
  [FileText, 'Parcel audit', 'Review recorded parcel events, operators and timestamps.', '/admin/directory?view=audit', 'View parcel audit'],
];

export default function AdminDashboard() {
  const { user } = useAuth();
  const [dbStatus, setDbStatus] = useState(null);
  const [loadingDb, setLoadingDb] = useState(true);

  const fetchDbStatus = async () => {
    setLoadingDb(true);
    try {
      const status = await authService.getDbStatus();
      setDbStatus(status);
    } catch (e) {
      console.error('Failed to query DB status:', e);
    } finally {
      setLoadingDb(false);
    }
  };

  useEffect(() => {
    fetchDbStatus();
  }, []);

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
      {/* Admin Header */}
      <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-4">
          <div className="w-14 h-14 shrink-0 rounded-2xl bg-gradient-to-tr from-indigo-700 to-indigo-500 text-white flex items-center justify-center font-bold text-xl shadow-md shadow-indigo-500/20">
            A
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="break-words text-xl font-extrabold text-slate-900">{user?.full_name || 'Campus Administrator'}</h1>
              <span className="px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-800 text-[10px] font-bold uppercase tracking-wider">
                Administrator
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-1 font-medium">
              University Security Governance & Central Logistics Control • GLA University
            </p>
          </div>
        </div>

        {/* Database Status Card */}
        <div className="w-full md:w-auto p-3.5 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <Database className="w-4 h-4 text-brand-600" />
            <div className="text-xs">
              <div className="font-bold text-slate-800">Database Engine:</div>
              <div className="text-slate-500">
                {loadingDb ? (
                  'Checking...'
                ) : dbStatus?.live_connected ? (
                  <span className="text-emerald-600 font-semibold flex items-center gap-1">
                    <CheckCircle2 className="w-3 h-3" /> Live Supabase PostgreSQL
                  </span>
                ) : (
                  <span className="text-amber-600 font-semibold flex items-center gap-1">
                    <ShieldAlert className="w-3 h-3" /> Database connection unavailable
                  </span>
                )}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={fetchDbStatus}
            disabled={loadingDb}
            title="Refresh DB status"
            className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-200/60 rounded-lg transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loadingDb ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      <DashboardActions actions={actions} />
      <ExpectedParcels staff />
      <PaymentArrivals staff admin />
      <NotificationHistory key={user?.id} admin />
    </div>
  );
}
