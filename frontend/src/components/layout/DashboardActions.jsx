import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';

export default function DashboardActions({ actions }) {
  return (
    <section aria-label="Dashboard actions" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {actions.map(([Icon, title, description, path, label]) => (
        <article key={title} className="flex flex-col rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-700">
            <Icon aria-hidden="true" className="h-5 w-5" />
          </div>
          <h2 className="mt-4 font-bold text-slate-900">{title}</h2>
          <p className="mb-4 mt-2 text-sm leading-relaxed text-slate-600">{description}</p>
          <Link to={path} className="mt-auto inline-flex min-h-11 w-fit items-center gap-2 rounded-lg border border-brand-200 px-3 py-2 text-sm font-semibold text-brand-800 hover:bg-brand-50">
            {label} <ArrowRight aria-hidden="true" className="h-4 w-4 shrink-0" />
          </Link>
        </article>
      ))}
    </section>
  );
}
