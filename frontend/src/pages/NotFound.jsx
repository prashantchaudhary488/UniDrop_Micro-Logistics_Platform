import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, PackageX } from 'lucide-react';

export default function NotFound() {
  return (
    <div className="max-w-md mx-auto py-24 text-center px-4 space-y-4">
      <div className="w-16 h-16 rounded-2xl bg-slate-100 text-slate-400 flex items-center justify-center mx-auto">
        <PackageX className="w-8 h-8" />
      </div>
      <h2 className="text-2xl font-bold text-slate-900">Page Not Found</h2>
      <p className="text-sm text-slate-600">The requested UniDrop route does not exist.</p>
      <Link
        to="/"
        className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-brand-600 text-white text-sm font-semibold hover:bg-brand-700 transition-colors"
      >
        <ArrowLeft className="w-4 h-4" />
        <span>Return to Home</span>
      </Link>
    </div>
  );
}
