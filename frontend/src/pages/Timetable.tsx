import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

import { apiFetch } from "../api/client";
import type { Section, Staff, Subject, TimetableSlot } from "../api/types";
import { useAuth } from "../auth/AuthContext";

const DAYS = [
  { value: 0, label: "الأحد" },
  { value: 1, label: "الاثنين" },
  { value: 2, label: "الثلاثاء" },
  { value: 3, label: "الأربعاء" },
  { value: 4, label: "الخميس" },
  { value: 5, label: "الجمعة" },
  { value: 6, label: "السبت" },
];

const DEFAULT_PERIODS = 8;

type LocalSlot = {
  day_of_week: number;
  period_no: number;
  subject_id: number;
  staff_id: number | null;
};

export default function Timetable() {
  const { can } = useAuth();
  const canManage = can("timetable.manage");
  const canManageStaff = can("academic.manage");

  const [sections, setSections] = useState<Section[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [staff, setStaff] = useState<Staff[]>([]);
  const [sectionId, setSectionId] = useState("");
  const [slots, setSlots] = useState<LocalSlot[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [day, setDay] = useState("0");
  const [periodNo, setPeriodNo] = useState("1");
  const [subjectId, setSubjectId] = useState("");
  const [staffId, setStaffId] = useState("");
  const [staffForm, setStaffForm] = useState({ full_name: "", job_title: "" });

  const loadStaff = useCallback(async () => {
    try {
      const data = await apiFetch<Staff[]>("/staff");
      setStaff(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل المعلمين");
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<Section[]>("/sections"),
      apiFetch<Subject[]>("/subjects"),
      apiFetch<Staff[]>("/staff"),
    ])
      .then(([sectionsData, subjectsData, staffData]) => {
        if (!active) return;
        setSections(sectionsData);
        setSubjects(subjectsData);
        setStaff(staffData);
        if (sectionsData.length > 0) {
          setSectionId(String(sectionsData[0].id));
        }
        if (subjectsData.length > 0) {
          setSubjectId(String(subjectsData[0].id));
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "تعذر تحميل البيانات");
      });
    return () => {
      active = false;
    };
  }, []);

  const loadSlots = useCallback(async () => {
    if (!sectionId) {
      setSlots([]);
      return;
    }
    setError(null);
    try {
      const data = await apiFetch<TimetableSlot[]>(`/timetable?section_id=${sectionId}`);
      setSlots(
        data.map((slot) => ({
          day_of_week: slot.day_of_week,
          period_no: slot.period_no,
          subject_id: slot.subject_id,
          staff_id: slot.staff_id,
        })),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل الجدول");
    }
  }, [sectionId]);

  useEffect(() => {
    void loadSlots();
  }, [loadSlots]);

  const maxPeriod = useMemo(() => {
    const highest = slots.reduce((max, slot) => Math.max(max, slot.period_no), 0);
    return Math.min(12, Math.max(DEFAULT_PERIODS, highest));
  }, [slots]);

  const subjectName = (id: number) =>
    subjects.find((subject) => subject.id === id)?.name ?? `#${id}`;
  const staffName = (id: number | null) =>
    id === null ? "—" : (staff.find((member) => member.id === id)?.full_name ?? `#${id}`);

  const slotAt = (dayValue: number, period: number) =>
    slots.find((slot) => slot.day_of_week === dayValue && slot.period_no === period);

  const setSlot = (event: FormEvent) => {
    event.preventDefault();
    if (!subjectId) return;
    const next: LocalSlot = {
      day_of_week: Number(day),
      period_no: Number(periodNo),
      subject_id: Number(subjectId),
      staff_id: staffId ? Number(staffId) : null,
    };
    setSlots((current) =>
      [
        ...current.filter(
          (slot) => !(slot.day_of_week === next.day_of_week && slot.period_no === next.period_no),
        ),
        next,
      ].sort((a, b) => a.day_of_week - b.day_of_week || a.period_no - b.period_no),
    );
    setMessage(null);
  };

  const clearSlot = (dayValue: number, period: number) => {
    setSlots((current) =>
      current.filter((slot) => !(slot.day_of_week === dayValue && slot.period_no === period)),
    );
    setMessage(null);
  };

  const save = async () => {
    if (!sectionId) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/timetable?section_id=${sectionId}`, {
        method: "PUT",
        body: JSON.stringify({ slots }),
      });
      await loadSlots();
      setMessage("تم حفظ الجدول");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر حفظ الجدول");
    } finally {
      setBusy(false);
    }
  };

  const addStaff = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      await apiFetch("/staff", {
        method: "POST",
        body: JSON.stringify({
          full_name: staffForm.full_name,
          job_title: staffForm.job_title || null,
        }),
      });
      setStaffForm({ full_name: "", job_title: "" });
      await loadStaff();
      setMessage("تم إضافة المعلم");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إضافة المعلم");
    }
  };

  const sectionName = (id: number) =>
    sections.find((section) => section.id === id)?.name ?? `#${id}`;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>الجدول الأسبوعي</h2>
          <p className="muted">اختر القسم ثم أضف الحصص واحفظ الجدول</p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      {message && <div className="success-box">{message}</div>}

      <section className="card">
        <div className="form-grid">
          <label className="field">
            <span>القسم</span>
            <select
              value={sectionId}
              onChange={(event) => {
                setSectionId(event.target.value);
                setMessage(null);
              }}
            >
              <option value="">اختر القسم</option>
              {sections.map((section) => (
                <option key={section.id} value={section.id}>
                  {sectionName(section.id)}
                </option>
              ))}
            </select>
          </label>
        </div>

        {!sectionId ? (
          <div className="muted">لا توجد أقسام بعد — أضف قسمًا من صفحة «الأكاديمي».</div>
        ) : (
          <>
            {canManage && (
              <form className="form-grid" onSubmit={setSlot}>
                <label className="field">
                  <span>اليوم</span>
                  <select value={day} onChange={(event) => setDay(event.target.value)}>
                    {DAYS.map((item) => (
                      <option key={item.value} value={item.value}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>رقم الحصة</span>
                  <input
                    type="number"
                    min={1}
                    max={12}
                    value={periodNo}
                    onChange={(event) => setPeriodNo(event.target.value)}
                  />
                </label>
                <label className="field">
                  <span>المادة</span>
                  <select value={subjectId} onChange={(event) => setSubjectId(event.target.value)}>
                    <option value="">اختر المادة</option>
                    {subjects.map((subject) => (
                      <option key={subject.id} value={subject.id}>
                        {subject.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>المعلم (اختياري)</span>
                  <select value={staffId} onChange={(event) => setStaffId(event.target.value)}>
                    <option value="">بدون معلم</option>
                    {staff.map((member) => (
                      <option key={member.id} value={member.id}>
                        {member.full_name}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="form-actions">
                  <button className="btn btn-primary" type="submit">
                    وضع الحصة
                  </button>
                </div>
              </form>
            )}

            <div className="table-card">
              <table className="table timetable-table">
                <thead>
                  <tr>
                    <th>الحصة</th>
                    {DAYS.map((item) => (
                      <th key={item.value}>{item.label}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {Array.from({ length: maxPeriod }, (_, index) => index + 1).map((period) => (
                    <tr key={period}>
                      <td>
                        <strong>{period}</strong>
                      </td>
                      {DAYS.map((item) => {
                        const slot = slotAt(item.value, period);
                        return (
                          <td key={item.value} className="slot-cell">
                            {slot ? (
                              <>
                                <span>{subjectName(slot.subject_id)}</span>
                                <span className="muted">{staffName(slot.staff_id)}</span>
                                {canManage && (
                                  <button
                                    className="btn btn-small btn-danger"
                                    type="button"
                                    onClick={() => clearSlot(item.value, period)}
                                  >
                                    إزالة
                                  </button>
                                )}
                              </>
                            ) : (
                              <span className="slot-empty">—</span>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {canManage && (
              <div className="form-actions" style={{ marginTop: 12 }}>
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={busy}
                  onClick={() => void save()}
                >
                  {busy ? "جارٍ الحفظ..." : "حفظ الجدول"}
                </button>
              </div>
            )}
          </>
        )}
      </section>

      {canManageStaff && (
        <section className="card">
          <h3>المعلمون</h3>
          <form className="form-grid" onSubmit={(event) => void addStaff(event)}>
            <label className="field">
              <span>اسم المعلم</span>
              <input
                value={staffForm.full_name}
                onChange={(event) => setStaffForm({ ...staffForm, full_name: event.target.value })}
                required
                minLength={2}
                placeholder="اسم المعلم"
              />
            </label>
            <label className="field">
              <span>المسمى الوظيفي</span>
              <input
                value={staffForm.job_title}
                onChange={(event) => setStaffForm({ ...staffForm, job_title: event.target.value })}
                placeholder="معلم رياضيات"
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit">
                إضافة معلم
              </button>
            </div>
          </form>
          {staff.length > 0 ? (
            <ul className="hint-list">
              {staff.map((member) => (
                <li key={member.id}>
                  {member.full_name}
                  {member.job_title ? ` — ${member.job_title}` : ""}
                </li>
              ))}
            </ul>
          ) : (
            <div className="muted">لا يوجد معلمون بعد.</div>
          )}
        </section>
      )}
    </div>
  );
}
