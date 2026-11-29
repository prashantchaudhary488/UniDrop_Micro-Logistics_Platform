import React, { useEffect, useRef, useState } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import { Package, Lock, Mail, ShieldAlert, ArrowRight, UserCheck, Sparkles, Building2, User } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import authService from '../../services/authService';

export default function Login() {
  const { login, demoLogin, isLoading } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  // Redirection destination after login
  const from = location.state?.from?.pathname;

  const handleRedirect = (role) => {
    if (from && from !== '/unauthorized') {
      navigate(from, { replace: true });
      return;
    }
    if (role === 'admin') navigate('/admin', { replace: true });
    else if (role === 'hub_staff') navigate('/hub', { replace: true });
    else if (role === 'hostel_runner') navigate('/hostel/dropoff', { replace: true });
    else navigate('/student', { replace: true });
  };

  const [demoEnabled, setDemoEnabled] = useState(false);
  const pending = useRef(false);

  useEffect(() => {
    let active = true;
    authService.getDbStatus().then(status => {
      if (active) setDemoEnabled(status?.demo_login_enabled === true);
    }).catch(() => {});
    return () => { active = false; };
  }, []);

  const submit = async (operation) => {
    if (pending.current || isLoading) return;
    pending.current = true;
    setError(null);
    setSubmitting(true);
    try {
      const result = await operation();
      if (result.success) handleRedirect(result.user.role);
      else setError(result.error);
    } finally {
      pending.current = false;
      setSubmitting(false);
    }
  };

  const handleFormSubmit = (event) => {
    event.preventDefault();
    return submit(() => login(email, password));
  };

  const handleQuickDemoLogin = (role) => {
    if (demoEnabled) return submit(() => demoLogin(role));
  };

  return (
    <div className="min-h-[80vh] flex items-center justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="max-w-md w-full space-y-8 bg-white p-8 sm:p-10 rounded-2xl border border-slate-200 shadow-xl shadow-slate-200/50">
        {/* Header */}
        <div className="text-center space-y-2">
          <div className="w-12 h-12 rounded-xl bg-gradient-to-tr from-brand-700 to-brand-500 text-white flex items-center justify-center mx-auto shadow-md shadow-brand-500/20">
            <Package className="w-6 h-6" />
          </div>
          <h2 className="text-2xl font-extrabold text-slate-900 tracking-tight">
            Sign In to UniDrop
          </h2>
          <p className="text-xs text-slate-500 font-medium">
            GLA University Campus Parcel Management & Micro-Logistics
          </p>
        </div>

        {/* Demo Fast Login Switcher (Evaluation Utility) */}
        {demoEnabled && <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/80 space-y-2.5">
          <div className="flex items-center gap-1.5 text-xs font-bold text-slate-700 uppercase tracking-wider">
            <Sparkles className="w-3.5 h-3.5 text-brand-600" />
            <span>Quick Demo Role Logins</span>
          </div>
          <p className="text-[11px] text-slate-500">
            Test role-based access control with one-click synthetic profiles:
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
            <button
              type="button"
              onClick={() => handleQuickDemoLogin('student')}
              disabled={submitting || isLoading}
              className="flex items-center justify-center gap-1 px-2.5 py-2 rounded-lg bg-white border border-slate-200 text-xs font-semibold text-slate-700 hover:border-brand-500 hover:text-brand-600 shadow-sm transition-all text-center"
            >
              <User className="w-3.5 h-3.5 text-brand-500" />
              <span>Student</span>
            </button>
            <button
              type="button"
              onClick={() => handleQuickDemoLogin('hub_staff')}
              disabled={submitting || isLoading}
              className="flex items-center justify-center gap-1 px-2.5 py-2 rounded-lg bg-white border border-slate-200 text-xs font-semibold text-slate-700 hover:border-brand-500 hover:text-brand-600 shadow-sm transition-all text-center"
            >
              <Building2 className="w-3.5 h-3.5 text-sky-600" />
              <span>Hub Staff</span>
            </button>
            <button
              type="button"
              onClick={() => handleQuickDemoLogin('admin')}
              disabled={submitting || isLoading}
              className="flex items-center justify-center gap-1 px-2.5 py-2 rounded-lg bg-white border border-slate-200 text-xs font-semibold text-slate-700 hover:border-brand-500 hover:text-brand-600 shadow-sm transition-all text-center"
            >
              <UserCheck className="w-3.5 h-3.5 text-indigo-600" />
              <span>Admin</span>
            </button>
          </div>
        </div>}

        {/* Error Alert */}
        {error && (
          <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-start gap-2.5">
            <ShieldAlert className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">Authentication Failed</p>
              <p className="text-rose-600 mt-0.5">{error}</p>
            </div>
          </div>
        )}

        {/* Manual Login Form */}
        <form onSubmit={handleFormSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              University Email
            </label>
            <div className="relative">
              <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                <Mail className="w-4 h-4" />
              </div>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="student101@gla.ac.in"
                className="block w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-xl focus:ring-2 focus:ring-brand-500 focus:border-brand-500 transition-colors"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Password
            </label>
            <div className="relative">
              <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                <Lock className="w-4 h-4" />
              </div>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••••"
                className="block w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-xl focus:ring-2 focus:ring-brand-500 focus:border-brand-500 transition-colors"
              />
            </div>
            {demoEnabled && <p className="text-[11px] text-slate-400 mt-1">Default test password: <code className="text-slate-600 font-mono">password123</code></p>}
          </div>

          <button
            type="submit"
            disabled={submitting || isLoading}
            className="w-full flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl text-sm font-semibold text-white bg-brand-600 hover:bg-brand-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-brand-500 shadow-md shadow-brand-600/25 transition-all disabled:opacity-50"
          >
            <span>{submitting ? 'Verifying...' : 'Sign In'}</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </form>

        <div className="text-center text-xs text-slate-500">
          <Link to="/" className="text-brand-600 font-semibold hover:underline">
            ← Return to Overview
          </Link>
        </div>
      </div>
    </div>
  );
}
