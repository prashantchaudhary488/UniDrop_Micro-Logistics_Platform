import React, { lazy, Suspense } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import Navbar from './components/layout/Navbar';
import Footer from './components/layout/Footer';
import ProtectedRoute from './components/layout/ProtectedRoute';
import Welcome from './pages/Welcome';

const Login = lazy(() => import('./pages/auth/Login'));
const Unauthorized = lazy(() => import('./pages/auth/Unauthorized'));
const StudentDashboard = lazy(() => import('./pages/student/StudentDashboard'));
const HubDashboard = lazy(() => import('./pages/hub/HubDashboard'));
const ParcelScannerPage = lazy(() => import('./pages/hub/ParcelScannerPage'));
const AdminDashboard = lazy(() => import('./pages/admin/AdminDashboard'));
const ParcelManagementPage = lazy(() => import('./pages/ParcelManagementPage'));
const ParcelDetailPage = lazy(() => import('./components/parcels/ParcelDetailPage'));
const PickupDesk = lazy(() => import('./pages/PickupDesk'));
const HostelDeliveries = lazy(() => import('./pages/HostelDeliveries'));
const HostelLogistics = lazy(() => import('./pages/HostelLogistics'));
const AdminAnalytics = lazy(() => import('./pages/admin/AdminAnalytics'));
const AdminDirectory = lazy(() => import('./pages/admin/AdminDirectory'));
const NotFound = lazy(() => import('./pages/NotFound'));

export default function App() {

  return (
    <AuthProvider>
      <BrowserRouter>
        <div className="flex flex-col min-h-screen bg-slate-50 text-slate-900">
          <Navbar />
          <main className="flex-1">
            <Suspense fallback={<p role="status" className="mx-auto max-w-7xl px-4 py-8 text-sm text-slate-600">Loading page...</p>}>
              <Routes>
              {/* Public Routes */}
              <Route path="/" element={<Welcome />} />
              <Route path="/login" element={<Login />} />
              <Route path="/unauthorized" element={<Unauthorized />} />

              {/* Protected Role-Based Routes */}
              <Route
                path="/student"
                element={
                  <ProtectedRoute allowedRoles={['student', 'admin']}>
                    <StudentDashboard />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/hub"
                element={
                  <ProtectedRoute allowedRoles={['hub_staff', 'admin']}>
                    <HubDashboard />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/scan"
                element={
                  <ProtectedRoute allowedRoles={['hub_staff', 'admin']}>
                    <ParcelScannerPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/hub/scan"
                element={
                  <ProtectedRoute allowedRoles={['hub_staff', 'admin']}>
                    <ParcelScannerPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin"
                element={
                  <ProtectedRoute allowedRoles={['admin']}>
                    <AdminDashboard />
                  </ProtectedRoute>
                }
              />

              <Route
                path="/student/parcels/:parcelId"
                element={
                  <ProtectedRoute allowedRoles={['student']}>
                    <ParcelDetailPage scope="student" backTo="/student#my-parcels" />
                  </ProtectedRoute>
                }
              />
              {[
                { basePath: '/hub/parcels', roles: ['hub_staff', 'admin'] },
                { basePath: '/admin/parcels', roles: ['admin'] },
              ].flatMap(({ basePath, roles }) => [
                <Route key={basePath} path={basePath} element={
                  <ProtectedRoute allowedRoles={roles}>
                    <ParcelManagementPage basePath={basePath} />
                  </ProtectedRoute>
                } />,
                <Route key={basePath + '/:parcelId'} path={basePath + '/:parcelId'} element={
                  <ProtectedRoute allowedRoles={roles}>
                    <ParcelDetailPage scope="staff" backTo={basePath} />
                  </ProtectedRoute>
                } />,
              ])}

              <Route path="/hub/pickup" element={
                <ProtectedRoute allowedRoles={['hub_staff', 'admin']}><PickupDesk /></ProtectedRoute>
              } />

              <Route path="/hostel/dispatch" element={
                <ProtectedRoute allowedRoles={['hub_staff', 'admin']}><HostelLogistics /></ProtectedRoute>
              } />

              <Route path="/hostel/dropoff" element={
                <ProtectedRoute allowedRoles={['hostel_runner']}><HostelDeliveries runner /></ProtectedRoute>
              } />
              <Route path="/admin/analytics" element={
                <ProtectedRoute allowedRoles={['admin']}><AdminAnalytics /></ProtectedRoute>
              } />
              <Route path="/admin/directory" element={
                <ProtectedRoute allowedRoles={['admin']}><AdminDirectory /></ProtectedRoute>
              } />
              {/* 404 Fallback */}
              <Route path="*" element={<NotFound />} />
              </Routes>
            </Suspense>
          </main>
          <Footer />
        </div>
      </BrowserRouter>
    </AuthProvider>
  );
}
