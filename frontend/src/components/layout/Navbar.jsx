import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Package, MapPin, LogIn, LogOut } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

export default function Navbar() {
  const location = useLocation();
  const { user, isAuthenticated, role, logout } = useAuth();

  const getDashboardPath = () => {
    if (role === 'admin') return '/admin';
    if (role === 'hub_staff') return '/hub';
    if (role === 'hostel_runner') return '/hostel/dropoff';
    return '/student';
  };

  const parcelPath = role === 'admin' ? '/admin/parcels'
    : role === 'hub_staff' ? '/hub/parcels'
    : role === 'student' ? '/student#my-parcels' : null;

  const getRoleLabel = () => {
    if (role === 'admin') return 'Admin';
    if (role === 'hub_staff') return 'Hub Staff';
    if (role === 'hostel_runner') return 'Hostel Runner';
    return 'Student';
  };

  const getRoleBadgeColor = () => {
    if (role === 'admin') return 'bg-indigo-100 text-indigo-800 border-indigo-200';
    if (role === 'hub_staff') return 'bg-sky-100 text-sky-800 border-sky-200';
    return 'bg-brand-100 text-brand-800 border-brand-200';
  };

  return (
    <header className="sticky top-0 z-50 bg-white/95 backdrop-blur border-b border-slate-200">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between gap-3 min-h-16">
          {/* Logo & University Tag */}
          <div className="flex items-center gap-3">
            <Link to="/" className="flex items-center gap-2.5 group">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-brand-700 via-brand-600 to-brand-500 flex items-center justify-center text-white shadow-md shadow-brand-500/20 group-hover:scale-105 transition-transform">
                <Package className="w-5 h-5" />
              </div>
              <div className="flex flex-col">
                <div className="flex items-center gap-1.5">
                  <span className="text-xl font-extrabold tracking-tight text-slate-900 group-hover:text-brand-600 transition-colors">
                    UniDrop
                  </span>
                  <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-brand-100 text-brand-800 uppercase tracking-wider">
                    v1.0
                  </span>
                </div>
                <div className="flex items-center gap-1 text-[11px] text-slate-500 font-medium">
                  <MapPin className="w-3 h-3 text-brand-600" />
                  <span>GLA University Campus</span>
                </div>
              </div>
            </Link>
          </div>

          {/* Navigation Links */}
          <nav className="hidden xl:flex items-center gap-1 text-sm font-semibold text-slate-600">
            <Link
              to="/"
              className={`px-3 py-1.5 rounded-lg transition-colors ${
                location.pathname === '/' ? 'text-brand-700 bg-brand-50' : 'hover:text-slate-900 hover:bg-slate-100'
              }`}
            >
              Overview
            </Link>

            {isAuthenticated && (
              <Link
                to={getDashboardPath()}
                className={`px-3 py-1.5 rounded-lg transition-colors ${
                  location.pathname.startsWith(getDashboardPath())
                    ? 'text-brand-700 bg-brand-50'
                    : 'hover:text-slate-900 hover:bg-slate-100'
                }`}
              >
                My Dashboard
              </Link>
            )}

            {role === 'admin' && (
              <Link
                to="/hub"
                className={`px-3 py-1.5 rounded-lg transition-colors ${
                  location.pathname === '/hub' ? 'text-brand-700 bg-brand-50' : 'hover:text-slate-900 hover:bg-slate-100'
                }`}
              >
                Hub Operations
              </Link>
            )}

            {parcelPath && (
              <Link to={parcelPath} className="rounded-lg px-3 py-1.5 hover:bg-slate-100 hover:text-slate-900">
                {role === 'student' ? 'My parcels' : 'Manage parcels'}
              </Link>
            )}

            {(role === 'hub_staff' || role === 'admin') && (
              <Link
                to="/scan"
                className={`px-3 py-1.5 rounded-lg transition-colors ${
                  location.pathname === '/scan' ? 'text-brand-700 bg-brand-50' : 'hover:text-slate-900 hover:bg-slate-100'
                }`}
              >
                Scan Parcels
              </Link>
            )}

          </nav>

          {/* User session */}
          <div className="flex items-center gap-3">
            {isAuthenticated ? (
              <div className="flex items-center gap-2 pl-2 border-l border-slate-200">
                <div className="hidden sm:flex flex-col items-end">
                  <span className="text-xs font-bold text-slate-800 leading-tight">
                    {user?.full_name?.split(' ')[0] || 'User'}
                  </span>
                  <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded border uppercase tracking-wider ${getRoleBadgeColor()}`}>
                    {getRoleLabel()}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={logout}
                  aria-label="Sign out of UniDrop"
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-slate-700 hover:text-rose-600 hover:bg-rose-50 border border-slate-200 transition-colors"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Sign Out</span>
                </button>
              </div>
            ) : (
              <Link
                to="/login"
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold shadow-sm transition-all"
              >
                <LogIn className="w-3.5 h-3.5" />
                <span>Sign In</span>
              </Link>
            )}
          </div>
        </div>
        {isAuthenticated && (
          <nav aria-label="Account navigation" className="flex flex-wrap gap-x-4 gap-y-2 border-t border-slate-100 py-2 text-sm font-semibold text-brand-800 xl:hidden">
            <Link to={getDashboardPath()}>Dashboard</Link>
            {parcelPath && <Link to={parcelPath}>{role === 'student' ? 'My parcels' : 'Manage parcels'}</Link>}
            {(role === 'hub_staff' || role === 'admin') && <Link to="/scan">Scan parcels</Link>}
            {role === 'admin' && <Link to="/hub">Hub operations</Link>}
          </nav>
        )}
      </div>
    </header>
  );
}
