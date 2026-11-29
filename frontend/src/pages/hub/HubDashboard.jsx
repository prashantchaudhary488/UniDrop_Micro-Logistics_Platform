import PaymentArrivals from '../../components/parcels/PaymentArrivals';
import ExpectedParcels from '../../components/parcels/ExpectedParcels';
import React from 'react';
import DashboardActions from '../../components/layout/DashboardActions';
import { useAuth } from '../../context/AuthContext';
import { Package, ScanLine, CheckSquare, Truck, ShieldCheck, MapPin } from 'lucide-react';

const actions = [
  [Package, 'Parcel management', 'Find parcels, review exceptions and manage pickup shelves.', '/hub/parcels', 'Manage parcels'],
  [ScanLine, 'Label scanner', 'Scan parcel labels and review extracted details before registration.', '/scan', 'Launch parcel scanner'],
  [CheckSquare, 'Pickup verification', 'Verify an OTP or QR code when a student collects a parcel.', '/hub/pickup', 'Open Pickup Desk'],
  [Truck, 'Hostel dispatch', 'Prepare hostel batches, assign runners and track returns.', '/hostel/dispatch', 'Manage Hostel Batches'],
];

export default function HubDashboard() {
  const { user } = useAuth();

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
      {/* Hub Staff Header */}
      <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-4">
          <div className="w-14 h-14 shrink-0 rounded-2xl bg-gradient-to-tr from-sky-600 to-brand-500 text-white flex items-center justify-center font-bold text-xl shadow-md shadow-sky-500/20">
            H
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="break-words text-xl font-extrabold text-slate-900">{user?.full_name || 'Hub Operations'}</h1>
              <span className="px-2 py-0.5 rounded-full bg-sky-100 text-sky-800 text-[10px] font-bold uppercase tracking-wider">
                Hub Staff
              </span>
            </div>
            <div className="flex items-center gap-1.5 text-xs text-slate-500 mt-1 font-medium">
              <MapPin className="w-3.5 h-3.5 text-sky-600" />
              <span>Main Gate Central Hub Terminal • GLA University</span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs font-semibold px-3 py-1.5 rounded-xl bg-sky-50 text-sky-800 border border-sky-200">
          <ShieldCheck className="w-4 h-4 text-sky-600" />
          <span>Operational Station Authorized</span>
        </div>
      </div>

      <DashboardActions actions={actions} />
      <ExpectedParcels staff />
      <PaymentArrivals staff />
    </div>
  );
}
