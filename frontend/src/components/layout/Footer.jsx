import React from 'react';
import { Package, GraduationCap } from 'lucide-react';

export default function Footer() {
  return (
    <footer className="bg-white border-t border-slate-200 mt-auto">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="flex flex-col md:flex-row items-center justify-between gap-4 text-center md:text-left">
          <div className="flex items-center gap-2">
            <div className="w-6 h-6 rounded-lg bg-brand-600 flex items-center justify-center text-white text-xs">
              <Package className="w-3.5 h-3.5" />
            </div>
            <span className="font-bold text-slate-800 text-sm">UniDrop</span>
            <span className="text-slate-400 text-xs">|</span>
            <span className="text-slate-600 text-xs">AI-Powered Campus Parcel Management</span>
          </div>

          <div className="flex items-center gap-1.5 text-xs text-slate-500 font-medium">
            <GraduationCap className="w-4 h-4 text-brand-600" />
            <span>GLA University Mini Project • UniDrop v1.0</span>
          </div>

          <div className="text-xs text-slate-400">
            <span>FastAPI + React + Supabase Architecture</span>
          </div>
        </div>
      </div>
    </footer>
  );
}
