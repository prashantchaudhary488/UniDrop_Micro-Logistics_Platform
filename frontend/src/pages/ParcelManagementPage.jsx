import React from 'react';
import { Link } from 'react-router-dom';
import { ScanLine } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import ParcelList, { buttonClass } from '../components/parcels/ParcelList';

export default function ParcelManagementPage({ basePath }) {
  const { user } = useAuth();
  return (
    <div className="mx-auto max-w-7xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      <header className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <h1 className="text-2xl font-extrabold">Parcel management</h1>
        <Link to="/scan" className={buttonClass}><ScanLine aria-hidden="true" className="h-4 w-4" /> Scan a parcel</Link>
      </header>
      <ParcelList key={user.id} scope="staff" detailBase={basePath} />
    </div>
  );
}
