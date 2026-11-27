import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Building2, Package, ScanLine, ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { checkBackendHealth } from '../services/api';

const workflows = [
  [Package, 'Track your parcels', 'See parcel status and choose pickup or request hostel delivery when eligible.'],
  [ScanLine, 'Register incoming parcels', 'Scan shipping labels, review extracted details and assign parcels to students.'],
  [Building2, 'Coordinate hostel deliveries', 'Group parcels by hostel, assign runners and verify handover with a separate OTP.'],
  [ShieldCheck, 'Verify pickup', 'Collect parcels at the hub with a short-lived, single-use OTP or QR code.'],
];

const phases = [
  'Project foundation', 'Database and authentication', 'OCR and label review',
  'Parcel tracking and hub operations', 'Timetable scheduling and pickup verification',
  'Hostel delivery', 'Admin analytics and reports', 'Verification and release preparation',
];

const dashboards = {
  student: '/student', hub_staff: '/hub', hostel_runner: '/hostel/dropoff', admin: '/admin',
};

export default function Welcome() {
  const { isAuthenticated, role } = useAuth();
  const [health, setHealth] = useState(null);
  const [checking, setChecking] = useState(false);
  const dashboard = isAuthenticated && dashboards[role];

  async function checkHealth() {
    setChecking(true);
    setHealth(await checkBackendHealth());
    setChecking(false);
  }

  return (
    <div className="pb-12 sm:pb-16">
      <section className="border-b border-brand-100 bg-gradient-to-br from-brand-50 via-white to-sky-50">
        <div className="mx-auto max-w-7xl px-4 py-14 sm:px-6 sm:py-20 lg:px-8">
          <div className="max-w-3xl">
            <p className="text-sm font-semibold text-brand-800">GLA University · Mini Project</p>
            <h1 className="mt-4 text-4xl font-extrabold tracking-tight text-slate-900 sm:text-6xl">
              Campus parcels,<br className="hidden sm:block" /> <span className="text-brand-700">from arrival to handover</span>
            </h1>
            <p className="mt-5 max-w-xl text-base leading-relaxed text-slate-600 sm:text-lg">
              Track your deliveries, collect parcels at the campus hub or request delivery to your hostel.
            </p>
            <Link to={dashboard || '/login'} className="mt-7 inline-flex min-h-11 items-center gap-2 rounded-xl bg-brand-700 px-5 py-2.5 font-semibold text-white hover:bg-brand-800">
              {dashboard ? 'Open dashboard' : 'Sign in'} <ArrowRight aria-hidden="true" className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </section>

      <div className="mx-auto max-w-7xl space-y-10 px-4 pt-10 sm:px-6 lg:px-8">
        <section aria-labelledby="workflow-title">
          <h2 id="workflow-title" className="text-2xl font-bold tracking-tight text-slate-900">How UniDrop works</h2>
          <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {workflows.map(([Icon, title, description]) => (
              <article key={title} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="inline-flex rounded-xl bg-brand-50 p-2.5 text-brand-700"><Icon aria-hidden="true" className="h-5 w-5" /></div>
                <h3 className="mt-4 font-bold text-slate-900">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-600">{description}</p>
              </article>
            ))}
          </div>
          <p className="mt-4 text-sm text-slate-600">
            Pickup notifications are scheduled around class timetables. WhatsApp dispatch is simulated and the worker is disabled.
          </p>
        </section>

        <section aria-labelledby="milestones-title" className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
          <h2 id="milestones-title" className="text-xl font-bold text-slate-900">Eight development phases completed</h2>
          <ol className="mt-4 grid list-decimal gap-x-8 gap-y-2 pl-6 text-sm text-slate-700 sm:grid-cols-2">
            {phases.map(phase => <li key={phase}>{phase}</li>)}
          </ol>
        </section>

        <details className="rounded-xl border border-slate-200 bg-white px-5 py-4 text-sm text-slate-700">
          <summary className="cursor-pointer font-semibold text-slate-900">Developer information</summary>
          <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-3">
            <button type="button" onClick={checkHealth} disabled={checking} className="rounded-lg border border-slate-300 px-3 py-2 font-semibold hover:bg-slate-50 disabled:opacity-60">
              Check API health
            </button>
            {import.meta.env.DEV && (
              <a href="http://localhost:8000/docs" target="_blank" rel="noreferrer" className="font-semibold text-brand-800 underline underline-offset-4">Local API documentation</a>
            )}
            <span role="status">
              {checking ? 'Checking…' : health?.connected ? `API healthy · ${health.latencyMs} ms` : health ? 'API unavailable' : ''}
            </span>
          </div>
        </details>
      </div>
    </div>
  );
}
