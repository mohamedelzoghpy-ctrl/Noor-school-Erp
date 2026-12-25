import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiFetch } from "../api/client";
import type { AttendanceSheet, AttendanceStatus, Period, Section } from "../api/types";
import { useAuth } from "../auth/AuthContext";

const STATUS_OPTIONS: { value: AttendanceStatus; label: string }[] = [
  { value: "present", label: "حاضر" },
  { value: "absent", label: "غائب" },
  { value: "late", label: "متأخر" },
  { value: "excused", label: "بعذر" },
];

function todayIso(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

export default function Attendance() {
  const { can } = useAuth();
  const canManage = can("attendance.manage");

  const [sections, setSections] = useState<Section[]>([]);
  const [periods, setPeriods] = useState<Period[]>([]);
  const [sectionId, setSectionId] = useState("");
  const [attendanceDate, setAttendanceDate] = useState(todayIso());
  const [periodNo, setPeriodNo] = useState("0");
  const [sheet, setSheet] = useState<AttendanceSheet | null>(null);
  const [statuses, setStatuses] = useState<Record<number, AttendanceStatus>>({});
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([apiFetch<Section[]>("/sections"), apiFetch<Period[]>("/periods")])
      .then(([sectionsData, periodsData]) => {
        if (!active) return;
        setSections(sectionsData);
        setPeriods(periodsData);
        if (sectionsData.length > 0) {
          setSectionId(String(sectionsData[0].id));
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "تعذر تحميل البيانات");
      });
    return () => {
      active = false;
    };
  }, []);

  const loadSheet = useCallback(async () => {
    if (!sectionId) {
      setSheet(null);
      return;
    }
    setError(null);
    setMessage(null);
    try {
      const data = await apiFetch<AttendanceSheet>(
        `/attendance?section_id=${sectionId}&attendance_date=${attendanceDate}&period_no=${periodNo}`,
      );
      setSheet(data);
      const nextStatuses: Record<number, AttendanceStatus> = {};
      const nextReasons: Record<number, string> = {};
      for (const row of data.items) {
        nextStatuses[row.student_id] = row.status ?? "present";
        nextReasons[row.student_id] = row.reason ?? "";
      }
      setStatuses(nextStatuses);
      setReasons(nextReasons);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل كشف الحضور");
      setSheet(null);
    }
  }, [sectionId, attendanceDate, periodNo]);

  useEffect(() => {
    void loadSheet();
  }, [loadSheet]);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!sheet) return;
    setBusy(true);
    setError(null);
    try {
      const records = sheet.items.map((row) => ({
        student_id: row.student_id,
        status: statuses[row.student_id] ?? "present",
        reason: (reasons[row.student_id] ?? "").trim() || null,
      }));
      await apiFetch("/attendance", {
        method: "PUT",
        body: JSON.stringify({
          section_id: Number(sectionId),
          attendance_date: attendanceDate,
          period_no: Number(periodNo),
          records,
        }),
      });
      await loadSheet();
      setMessage(`تم حفظ حضور ${records.length} طالبًا`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر حفظ الحضور");
    } finally {
      setBusy(false);
    }
  };

  const sectionName = (id: number) =>
    sections.find((section) => section.id === id)?.name ?? `#${id}`;

  return (
    <div>
      <div className="page-head">
        <div>
          <h2>الحضور</h2>
          <p className="muted">اختر القسم والتاريخ ثم عدّل الحالات واحفظ</p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      {message && <div className="success-box">{message}</div>}

      <div className="card">
        <div className="form-grid">
          <label className="field">
            <span>القسم</span>
            <select value={sectionId} onChange={(event) => setSectionId(event.target.value)}>
              <option value="">اختر القسم</option>
              {sections.map((section) => (
                <option key={section.id} value={section.id}>
                  {sectionName(section.id)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>التاريخ</span>
            <input
              type="date"
              value={attendanceDate}
              onChange={(event) => setAttendanceDate(event.target.value)}
            />
          </label>
          <label className="field">
            <span>الفترة</span>
            <select value={periodNo} onChange={(event) => setPeriodNo(event.target.value)}>
              <option value="0">الحضور اليومي</option>
              {periods.map((period) => (
                <option key={period.id} value={period.seq}>
                  {period.name ?? `الحصة ${period.seq}`}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {!sectionId ? (
        <div className="card muted">لا توجد أقسام بعد — أضف قسمًا من صفحة «الأكاديمي».</div>
      ) : !sheet ? (
        <div className="muted">جارٍ التحميل...</div>
      ) : sheet.items.length === 0 ? (
        <div className="card muted">لا يوجد طلاب مسجلون في هذا القسم.</div>
      ) : (
        <form onSubmit={(event) => void save(event)}>
          <div className="card table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>الرقم</th>
                  <th>الاسم</th>
                  <th>الحالة</th>
                  <th>السبب</th>
                  <th>سابقًا</th>
                </tr>
              </thead>
              <tbody>
                {sheet.items.map((row) => (
                  <tr key={row.student_id}>
                    <td>{row.student_no}</td>
                    <td>{row.full_name}</td>
                    <td>
                      <select
                        value={statuses[row.student_id] ?? "present"}
                        disabled={!canManage}
                        onChange={(event) =>
                          setStatuses({
                            ...statuses,
                            [row.student_id]: event.target.value as AttendanceStatus,
                          })
                        }
                      >
                        {STATUS_OPTIONS.map((option) => (
                          <option key={option.value} value={option.value}>
                            {option.label}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <input
                        value={reasons[row.student_id] ?? ""}
                        disabled={!canManage}
                        placeholder="سبب الغياب/التأخر (اختياري)"
                        onChange={(event) =>
                          setReasons({ ...reasons, [row.student_id]: event.target.value })
                        }
                      />
                    </td>
                    <td>{row.status ? row.status : "غير مسجل"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {canManage && (
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                {busy ? "جارٍ الحفظ..." : "حفظ الحضور"}
              </button>
            </div>
          )}
        </form>
      )}
    </div>
  );
}
