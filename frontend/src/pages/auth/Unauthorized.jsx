import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ShieldX, ArrowLeft, Home } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

export default function Unauthorized() {
  const { user, role } = useAuth();
  const location = useLocation();
  const requiredRoles = location.state?.required || [];

  const getHomeDashboard = () => {
    if (role === 'admin') return '/admin';
    if (role === 'hub_staff') return '/hub';
    return '/student';
  };

  return (
    <div className="max-w-md mx-auto py-20 px-4 text-center space-y-6">
      <div className="w-16 h-16 rounded-2xl bg-rose-100 text-rose-600 flex items-center justify-center mx-auto shadow-sm">
        <ShieldX className="w-8 h-8" />
      </div>

      <div className="space-y-2">
        <h2 className="text-2xl font-extrabold text-slate-900 tracking-tight">
          403 — Access Restricted
        </h2>
        <p className="text-sm text-slate-600 leading-relaxed">
          Your account does not possess the required role permissions to access this campus module.
        </p>
      </div>

      <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 text-left space-y-2 text-xs">
        <div className="flex justify-between items-center">
          <span className="text-slate-500 font-medium">Signed in as:</span>
          <span className="font-semibold text-slate-800">{user?.email || 'Authenticated User'}</span>
        </div>
        <div className="flex justify-between items-center">
          <span className="text-slate-500 font-medium">Your Verified Role:</span>
          <span className="font-bold uppercase px-2 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px]">
            {role || 'student'}
          </span>
        </div>
        {requiredRoles.length > 0 && (
          <div className="flex justify-between items-center pt-1 border-t border-slate-200">
            <span className="text-slate-500 font-medium">Required Privilege:</span>
            <span className="font-mono text-slate-700">{requiredRoles.join(' or ')}</span>
          </div>
        )}
      </div>

      <div className="flex items-center justify-center gap-3">
        <Link
          to={getHomeDashboard()}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold shadow-sm transition-all"
        >
          <Home className="w-4 h-4" />
          <span>My Dashboard</span>
        </Link>
        <Link
          to="/"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 text-xs font-semibold shadow-sm transition-all"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Overview</span>
        </Link>
      </div>
    </div>
  );
}
