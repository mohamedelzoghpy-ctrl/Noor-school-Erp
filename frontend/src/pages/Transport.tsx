import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiFetch, apiFetchPage } from "../api/client";
import Pagination from "../components/Pagination";
import { useAuth } from "../auth/AuthContext";
import type { Bus, Route, RouteStop, TransportAssignment } from "../api/transportInventoryTypes";

type Student = {
  id: number;
  student_no: string;
  full_name: string;
};

type AcademicYear = { id: number; name: string; is_active: boolean };

const PAGE_SIZE = 20;

const money = (value: number | string | null | undefined) => `${Number(value ?? 0).toFixed(2)}`;

export default function Transport() {
  const { can } = useAuth();
  const canManageTransport = can("transport.manage");

  const [buses, setBuses] = useState<Bus[]>([]);
  const [routes, setRoutes] = useState<Route[]>([]);
  const [assignments, setAssignments] = useState<TransportAssignment[]>([]);
  const [assignmentPage, setAssignmentPage] = useState(1);
  const [assignmentTotal, setAssignmentTotal] = useState(0);
  const [students, setStudents] = useState<Student[]>([]);
  const [years, setYears] = useState<AcademicYear[]>([]);

  const [busName, setBusName] = useState("");
  const [busPlate, setBusPlate] = useState("");
  const [busCapacity, setBusCapacity] = useState("");
  const [busDriver, setBusDriver] = useState("");

  const [routeName, setRouteName] = useState("");
  const [routeBusId, setRouteBusId] = useState("");
  const [routeFee, setRouteFee] = useState("0");

  const [stopRouteId, setStopRouteId] = useState("");
  const [stopName, setStopName] = useState("");
  const [stopSeq, setStopSeq] = useState("1");

  const [assignStudentId, setAssignStudentId] = useState("");
  const [assignYearId, setAssignYearId] = useState("");
  const [assignRouteId, setAssignRouteId] = useState("");
  const [assignStopId, setAssignStopId] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadBuses = useCallback(async () => {
    setBuses(await apiFetch<Bus[]>("/transport/buses"));
  }, []);

  const loadRoutes = useCallback(async () => {
    setRoutes(await apiFetch<Route[]>("/transport/routes"));
  }, []);

  const loadAssignments = useCallback(async (page = 1) => {
    const result = await apiFetchPage<TransportAssignment[]>(
      `/transport/assignments?page=${page}&page_size=${PAGE_SIZE}`,
    );
    setAssignments(result.data);
    setAssignmentTotal(result.total);
    setAssignmentPage(result.page);
  }, []);

  const loadStudents = useCallback(async () => {
    const data = await apiFetch<{ items: Student[] }>("/students?page_size=100");
    setStudents(data.items);
  }, []);

  const loadYears = useCallback(async () => {
    setYears(await apiFetch<AcademicYear[]>("/academic-years"));
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await Promise.all([loadBuses(), loadRoutes(), loadStudents(), loadYears()]);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "تعذر تحميل النقل");
      }
    })();
    return () => {
      active = false;
    };
  }, [loadBuses, loadRoutes, loadStudents, loadYears]);

  useEffect(() => {
    void loadAssignments(assignmentPage).catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل التسجيلات"),
    );
  }, [assignmentPage, loadAssignments]);

  const createBus = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch("/transport/buses", {
        method: "POST",
        body: JSON.stringify({
          name: busName,
          plate_no: busPlate || null,
          capacity: busCapacity ? Number(busCapacity) : null,
          driver_name: busDriver || null,
        }),
      });
      setBusName("");
      setBusPlate("");
      setBusCapacity("");
      setBusDriver("");
      await loadBuses();
      setMessage("تمت إضافة الحافلة");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إضافة الحافلة");
    } finally {
      setBusy(false);
    }
  };

  const createRoute = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch("/transport/routes", {
        method: "POST",
        body: JSON.stringify({
          name: routeName,
          bus_id: routeBusId ? Number(routeBusId) : null,
          fee_amount: Number(routeFee) || 0,
        }),
      });
      setRouteName("");
      setRouteBusId("");
      setRouteFee("0");
      await loadRoutes();
      setMessage("تمت إضافة خط النقل");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إضافة خط النقل");
    } finally {
      setBusy(false);
    }
  };

  const createStop = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (!stopRouteId) throw new Error("اختر خط النقل");
      if (!stopName.trim()) throw new Error("اسم المحطة مطلوب");
      await apiFetch(`/transport/routes/${stopRouteId}/stops`, {
        method: "POST",
        body: JSON.stringify({ name: stopName, seq: Number(stopSeq) || 1 }),
      });
      setStopName("");
      setStopSeq("1");
      await loadRoutes();
      setMessage("تمت إضافة المحطة");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إضافة المحطة");
    } finally {
      setBusy(false);
    }
  };

  const createAssignment = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (!assignStudentId) throw new Error("اختر الطالب");
      if (!assignYearId) throw new Error("اختر السنة الدراسية");
      if (!assignRouteId) throw new Error("اختر خط النقل");
      await apiFetch("/transport/assignments", {
        method: "POST",
        body: JSON.stringify({
          student_id: Number(assignStudentId),
          academic_year_id: Number(assignYearId),
          route_id: Number(assignRouteId),
          stop_id: assignStopId ? Number(assignStopId) : null,
        }),
      });
      await loadAssignments(assignmentPage);
      setMessage("تم تسجيل الطالب في النقل");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تسجيل الطالب في النقل");
    } finally {
      setBusy(false);
    }
  };

  const removeAssignment = async (id: number) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/transport/assignments/${id}`, { method: "DELETE" });
      await loadAssignments(assignmentPage);
      setMessage("تم إلغاء تسجيل الطالب في النقل");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إلغاء التسجيل");
    } finally {
      setBusy(false);
    }
  };

  const stopsOf = (routeId: number) => routes.find((route) => route.id === routeId)?.stops ?? [];

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>النقل المدرسي</h2>
          <p className="muted">الحافلات، خطوط الطلب، المحطات، وتسجيل الطلاب.</p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      {message && <div className="success-box">{message}</div>}

      <section className="card">
        <h3>الحافلات</h3>
        {canManageTransport && (
          <form className="form-grid" onSubmit={(event) => void createBus(event)}>
            <label className="field">
              <span>اسم الحافلة</span>
              <input
                value={busName}
                onChange={(event) => setBusName(event.target.value)}
                required
                minLength={2}
              />
            </label>
            <label className="field">
              <span>رقم التاكسى</span>
              <input value={busPlate} onChange={(event) => setBusPlate(event.target.value)} />
            </label>
            <label className="field">
              <span>السعة</span>
              <input
                type="number"
                min="1"
                max="200"
                value={busCapacity}
                onChange={(event) => setBusCapacity(event.target.value)}
              />
            </label>
            <label className="field">
              <span>السائق</span>
              <input value={busDriver} onChange={(event) => setBusDriver(event.target.value)} />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                إضافة حافلة
              </button>
            </div>
          </form>
        )}
        <div className="table-card" style={{ marginTop: 12 }}>
          <table className="table">
            <thead>
              <tr>
                <th>الاسم</th>
                <th>التاكسى</th>
                <th>السعة</th>
                <th>السائق</th>
                <th>الحالة</th>
              </tr>
            </thead>
            <tbody>
              {buses.length === 0 ? (
                <tr>
                  <td className="empty-cell" colSpan={5}>
                    لا توجد حافلات.
                  </td>
                </tr>
              ) : (
                buses.map((bus) => (
                  <tr key={bus.id}>
                    <td>{bus.name}</td>
                    <td>{bus.plate_no ?? "—"}</td>
                    <td>{bus.capacity ?? "—"}</td>
                    <td>{bus.driver_name ?? "—"}</td>
                    <td>
                      <span className={`badge ${bus.is_active ? "badge-active" : ""}`}>
                        {bus.is_active ? "فعّالة" : "موقوفة"}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card">
        <h3>خطوط الطلب</h3>
        {canManageTransport && (
          <form className="form-grid" onSubmit={(event) => void createRoute(event)}>
            <label className="field">
              <span>اسم الخط</span>
              <input
                value={routeName}
                onChange={(event) => setRouteName(event.target.value)}
                required
                minLength={2}
              />
            </label>
            <label className="field">
              <span>الحافلة</span>
              <select value={routeBusId} onChange={(event) => setRouteBusId(event.target.value)}>
                <option value="">بدون حافلة</option>
                {buses
                  .filter((bus) => bus.is_active)
                  .map((bus) => (
                    <option key={bus.id} value={bus.id}>
                      {bus.name}
                    </option>
                  ))}
              </select>
            </label>
            <label className="field">
              <span>الرسوم الشهرية</span>
              <input
                type="number"
                min="0"
                step="0.01"
                value={routeFee}
                onChange={(event) => setRouteFee(event.target.value)}
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                إضافة خط
              </button>
            </div>
          </form>
        )}

        <div className="table-card" style={{ marginTop: 12 }}>
          <table className="table">
            <thead>
              <tr>
                <th>الخط</th>
                <th>الحافلة</th>
                <th>الرسوم</th>
                <th>المحطات</th>
                <th>الحالة</th>
              </tr>
            </thead>
            <tbody>
              {routes.length === 0 ? (
                <tr>
                  <td className="empty-cell" colSpan={5}>
                    لا توجد خطوط.
                  </td>
                </tr>
              ) : (
                routes.map((route) => (
                  <tr key={route.id}>
                    <td>{route.name}</td>
                    <td>{route.bus_name ?? "—"}</td>
                    <td>{money(route.fee_amount)}</td>
                    <td>{route.stops.length}</td>
                    <td>
                      <span className={`badge ${route.is_active ? "badge-active" : ""}`}>
                        {route.is_active ? "فعّال" : "موقوف"}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <details style={{ marginTop: 14 }}>
          <summary className="muted" style={{ cursor: "pointer" }}>
            إضافة محطة لخط
          </summary>
          <form
            className="form-grid"
            onSubmit={(event) => void createStop(event)}
            style={{ marginTop: 10 }}
          >
            <label className="field">
              <span>الخط</span>
              <select
                value={stopRouteId}
                onChange={(event) => setStopRouteId(event.target.value)}
                required
              >
                <option value="">اختر الخط</option>
                {routes.map((route) => (
                  <option key={route.id} value={route.id}>
                    {route.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>اسم المحطة</span>
              <input
                value={stopName}
                onChange={(event) => setStopName(event.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>الترتيب</span>
              <input
                type="number"
                min="1"
                value={stopSeq}
                onChange={(event) => setStopSeq(event.target.value)}
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                إضافة محطة
              </button>
            </div>
          </form>
        </details>

        <div style={{ marginTop: 14 }}>
          <ul className="hint-list">
            {routes.map((route) => (
              <li key={route.id}>
                <strong>{route.name}</strong> —{" "}
                {route.stops.length === 0
                  ? "لا محطات بعد"
                  : route.stops
                      .slice()
                      .sort((a, b) => a.seq - b.seq)
                      .map((stop: RouteStop) => stop.name)
                      .join(" ← ")}
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="card">
        <h3>تسجيل طالب في النقل</h3>
        {canManageTransport ? (
          <form className="form-grid" onSubmit={(event) => void createAssignment(event)}>
            <label className="field">
              <span>الطالب</span>
              <select
                value={assignStudentId}
                onChange={(event) => setAssignStudentId(event.target.value)}
                required
              >
                <option value="">اختر الطالب</option>
                {students.map((student) => (
                  <option key={student.id} value={student.id}>
                    {student.student_no} — {student.full_name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>السنة الدراسية</span>
              <select
                value={assignYearId}
                onChange={(event) => setAssignYearId(event.target.value)}
                required
              >
                <option value="">اختر السنة</option>
                {years.map((year) => (
                  <option key={year.id} value={year.id}>
                    {year.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>الخط</span>
              <select
                value={assignRouteId}
                onChange={(event) => setAssignRouteId(event.target.value)}
                required
              >
                <option value="">اختر الخط</option>
                {routes
                  .filter((route) => route.is_active)
                  .map((route) => (
                    <option key={route.id} value={route.id}>
                      {route.name}
                    </option>
                  ))}
              </select>
            </label>
            <label className="field">
              <span>المحطة (اختياري)</span>
              <select
                value={assignStopId}
                onChange={(event) => setAssignStopId(event.target.value)}
              >
                <option value="">بدون محطة</option>
                {assignRouteId
                  ? stopsOf(Number(assignRouteId))
                      .slice()
                      .sort((a, b) => a.seq - b.seq)
                      .map((stop: RouteStop) => (
                        <option key={stop.id} value={stop.id}>
                          {stop.seq}. {stop.name}
                        </option>
                      ))
                  : null}
              </select>
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                تسجيل
              </button>
            </div>
          </form>
        ) : (
          <p className="muted">تسجيل الطلاب يحتاج صلاحية إدارة النقل.</p>
        )}
      </section>

      <section className="card">
        <h3>الطلاب المسجلون في النقل</h3>
        {assignments.length === 0 ? (
          <div className="muted">لا يوجد طلاب مسجلون.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>الطالب</th>
                  <th>السنة</th>
                  <th>الخط</th>
                  <th>المحطة</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {assignments.map((assignment) => (
                  <tr key={assignment.id}>
                    <td>
                      {assignment.student_no} — {assignment.full_name}
                    </td>
                    <td>
                      {years.find((year) => year.id === assignment.academic_year_id)?.name ??
                        assignment.academic_year_id}
                    </td>
                    <td>{assignment.route_name}</td>
                    <td>{assignment.stop_name ?? "—"}</td>
                    <td>
                      {canManageTransport && (
                        <button
                          className="btn btn-small btn-danger"
                          disabled={busy}
                          onClick={() => void removeAssignment(assignment.id)}
                        >
                          إلغاء التسجيل
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination
              page={assignmentPage}
              pageSize={PAGE_SIZE}
              total={assignmentTotal}
              onPageChange={setAssignmentPage}
            />
          </div>
        )}
      </section>
    </div>
  );
}
