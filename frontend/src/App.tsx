import type { ReactElement } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { AuthProvider, useAuth } from "./auth/AuthContext";
import Layout from "./components/Layout";
import Academic from "./pages/Academic";
import AuditLogs from "./pages/AuditLogs";
import Attendance from "./pages/Attendance";
import Dashboard from "./pages/Dashboard";
import Fees from "./pages/Fees";
import Grades from "./pages/Grades";
import Hr from "./pages/Hr";
import Inventory from "./pages/Inventory";
import Login from "./pages/Login";
import Notifications from "./pages/Notifications";
import Portal from "./pages/Portal";
import Reports from "./pages/Reports";
import Students from "./pages/Students";
import Timetable from "./pages/Timetable";
import Transport from "./pages/Transport";
import Users from "./pages/Users";

function RequireAuth({ children }: { children: ReactElement }) {
  const { me, loading } = useAuth();
  if (loading) {
    return <div className="center-page">جارٍ التحميل...</div>;
  }
  if (!me) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route
            path="/"
            element={
              <RequireAuth>
                <Layout />
              </RequireAuth>
            }
          >
            <Route index element={<Dashboard />} />
            <Route path="students" element={<Students />} />
            <Route path="academic" element={<Academic />} />
            <Route path="timetable" element={<Timetable />} />
            <Route path="attendance" element={<Attendance />} />
            <Route path="grades" element={<Grades />} />
            <Route path="fees" element={<Fees />} />
            <Route path="hr" element={<Hr />} />
            <Route path="transport" element={<Transport />} />
            <Route path="users" element={<Users />} />
            <Route path="inventory" element={<Inventory />} />
            <Route path="reports" element={<Reports />} />
            <Route path="audit" element={<AuditLogs />} />
            <Route path="notifications" element={<Notifications />} />
            <Route path="portal" element={<Portal />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
