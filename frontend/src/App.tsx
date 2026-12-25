import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { AuthProvider } from "./auth/AuthContext";
import { PasswordChangedOutlet, RequireAuth, RequirePermission } from "./auth/guards";
import Layout from "./components/Layout";
import Academic from "./pages/Academic";
import Accounting from "./pages/Accounting";
import AuditLogs from "./pages/AuditLogs";
import Attendance from "./pages/Attendance";
import ChangePassword from "./pages/ChangePassword";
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
            <Route path="change-password" element={<ChangePassword />} />
            <Route element={<PasswordChangedOutlet />}>
              <Route index element={<Dashboard />} />
              <Route
                path="students"
                element={
                  <RequirePermission permission="students.view">
                    <Students />
                  </RequirePermission>
                }
              />
              <Route
                path="academic"
                element={
                  <RequirePermission permission="academic.view">
                    <Academic />
                  </RequirePermission>
                }
              />
              <Route
                path="timetable"
                element={
                  <RequirePermission permission="timetable.view">
                    <Timetable />
                  </RequirePermission>
                }
              />
              <Route
                path="attendance"
                element={
                  <RequirePermission permission="attendance.view">
                    <Attendance />
                  </RequirePermission>
                }
              />
              <Route
                path="grades"
                element={
                  <RequirePermission permission="grades.view">
                    <Grades />
                  </RequirePermission>
                }
              />
              <Route
                path="fees"
                element={
                  <RequirePermission permission="fees.view">
                    <Fees />
                  </RequirePermission>
                }
              />
              <Route
                path="accounting"
                element={
                  <RequirePermission permission="accounting.view">
                    <Accounting />
                  </RequirePermission>
                }
              />
              <Route
                path="hr"
                element={
                  <RequirePermission permission="staff.view">
                    <Hr />
                  </RequirePermission>
                }
              />
              <Route
                path="transport"
                element={
                  <RequirePermission permission="transport.view">
                    <Transport />
                  </RequirePermission>
                }
              />
              <Route
                path="users"
                element={
                  <RequirePermission permission="users.view">
                    <Users />
                  </RequirePermission>
                }
              />
              <Route
                path="inventory"
                element={
                  <RequirePermission permission="inventory.view">
                    <Inventory />
                  </RequirePermission>
                }
              />
              <Route
                path="reports"
                element={
                  <RequirePermission permission="reports.view">
                    <Reports />
                  </RequirePermission>
                }
              />
              <Route
                path="audit"
                element={
                  <RequirePermission permission="reports.view">
                    <AuditLogs />
                  </RequirePermission>
                }
              />
              <Route
                path="notifications"
                element={
                  <RequirePermission permission="notifications.manage">
                    <Notifications />
                  </RequirePermission>
                }
              />
              <Route
                path="portal"
                element={
                  <RequirePermission permission="portal.access">
                    <Portal />
                  </RequirePermission>
                }
              />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
