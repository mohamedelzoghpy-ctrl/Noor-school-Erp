import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiFetch } from "../api/client";
import type { AcademicYear, GradeLevel, Section, Subject, Term } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import AttachmentsPanel from "../components/AttachmentsPanel";

const EMPTY_YEAR = { name: "", start_date: "", end_date: "", is_active: false };
const EMPTY_LEVEL = { name: "", seq: "1" };
const EMPTY_SECTION = { academic_year_id: "", grade_level_id: "", name: "", capacity: "30" };
const EMPTY_SUBJECT = { name: "", code: "", weekly_periods: "0", max_mark: "100", pass_mark: "50" };
const EMPTY_TERM = { name: "", seq: "1", start_date: "", end_date: "" };

export default function Academic() {
  const { can } = useAuth();
  const canManage = can("academic.manage");
  const canViewAttachments = can("attachments.view");

  const [years, setYears] = useState<AcademicYear[]>([]);
  const [levels, setLevels] = useState<GradeLevel[]>([]);
  const [sections, setSections] = useState<Section[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [attachmentsTarget, setAttachmentsTarget] = useState<{
    type: string;
    id: number;
    name: string;
  } | null>(null);

  const [yearForm, setYearForm] = useState(EMPTY_YEAR);
  const [levelForm, setLevelForm] = useState(EMPTY_LEVEL);
  const [sectionForm, setSectionForm] = useState(EMPTY_SECTION);
  const [subjectForm, setSubjectForm] = useState(EMPTY_SUBJECT);

  const [termsYearId, setTermsYearId] = useState<number | null>(null);
  const [terms, setTerms] = useState<Term[]>([]);
  const [termForm, setTermForm] = useState(EMPTY_TERM);

  const loadAll = useCallback(async () => {
    try {
      const [yearsData, levelsData, sectionsData, subjectsData] = await Promise.all([
        apiFetch<AcademicYear[]>("/academic-years"),
        apiFetch<GradeLevel[]>("/grade-levels"),
        apiFetch<Section[]>("/sections"),
        apiFetch<Subject[]>("/subjects"),
      ]);
      setYears(yearsData);
      setLevels(levelsData);
      setSections(sectionsData);
      setSubjects(subjectsData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل البيانات");
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const execute = async (action: () => Promise<unknown>) => {
    setError(null);
    try {
      await action();
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تنفيذ العملية");
    }
  };

  const removeItem = async (path: string) => {
    if (!window.confirm("هل تريد الحذف؟")) return;
    await execute(() => apiFetch(path, { method: "DELETE" }));
  };

  const loadTerms = useCallback(async (yearId: number) => {
    try {
      const data = await apiFetch<Term[]>(`/academic-years/${yearId}/terms`);
      setTerms(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل الفصول");
    }
  }, []);

  const toggleTerms = async (yearId: number) => {
    if (termsYearId === yearId) {
      setTermsYearId(null);
      setTerms([]);
      return;
    }
    setTermsYearId(yearId);
    setTermForm({ ...EMPTY_TERM, seq: String(terms.length + 1) });
    await loadTerms(yearId);
  };

  const saveYear = async (event: FormEvent) => {
    event.preventDefault();
    await execute(() =>
      apiFetch("/academic-years", {
        method: "POST",
        body: JSON.stringify({
          name: yearForm.name,
          start_date: yearForm.start_date,
          end_date: yearForm.end_date,
          is_active: yearForm.is_active,
        }),
      }),
    );
    setYearForm(EMPTY_YEAR);
  };

  const saveLevel = async (event: FormEvent) => {
    event.preventDefault();
    await execute(() =>
      apiFetch("/grade-levels", {
        method: "POST",
        body: JSON.stringify({ name: levelForm.name, seq: Number(levelForm.seq) || 0 }),
      }),
    );
    setLevelForm(EMPTY_LEVEL);
  };

  const saveSection = async (event: FormEvent) => {
    event.preventDefault();
    await execute(() =>
      apiFetch("/sections", {
        method: "POST",
        body: JSON.stringify({
          academic_year_id: Number(sectionForm.academic_year_id),
          grade_level_id: Number(sectionForm.grade_level_id),
          name: sectionForm.name,
          capacity: sectionForm.capacity ? Number(sectionForm.capacity) : null,
        }),
      }),
    );
    setSectionForm(EMPTY_SECTION);
  };

  const saveSubject = async (event: FormEvent) => {
    event.preventDefault();
    await execute(() =>
      apiFetch("/subjects", {
        method: "POST",
        body: JSON.stringify({
          name: subjectForm.name,
          code: subjectForm.code || null,
          weekly_periods: Number(subjectForm.weekly_periods) || 0,
          max_mark: Number(subjectForm.max_mark) || 100,
          pass_mark: Number(subjectForm.pass_mark) || 0,
        }),
      }),
    );
    setSubjectForm(EMPTY_SUBJECT);
  };

  const saveTerm = async (event: FormEvent) => {
    event.preventDefault();
    if (termsYearId === null) return;
    await execute(async () => {
      await apiFetch(`/academic-years/${termsYearId}/terms`, {
        method: "POST",
        body: JSON.stringify({
          name: termForm.name,
          seq: Number(termForm.seq) || 1,
          start_date: termForm.start_date,
          end_date: termForm.end_date,
        }),
      });
      await loadTerms(termsYearId);
    });
    setTermForm(EMPTY_TERM);
  };

  const levelName = (id: number) => levels.find((level) => level.id === id)?.name ?? `#${id}`;
  const yearName = (id: number) => years.find((year) => year.id === id)?.name ?? `#${id}`;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>الأكاديمي</h2>
          <p className="muted">السنوات الدراسية، الفصول، الصفوف، الأقسام، المواد</p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}

      {/* ------------------------------------------------ السنوات الدراسية */}
      <section className="card">
        <h3>السنوات الدراسية</h3>
        {canManage && (
          <form className="form-grid" onSubmit={(event) => void saveYear(event)}>
            <label className="field">
              <span>الاسم</span>
              <input
                value={yearForm.name}
                onChange={(event) => setYearForm({ ...yearForm, name: event.target.value })}
                required
                placeholder="2026-2027"
              />
            </label>
            <label className="field">
              <span>تاريخ البداية</span>
              <input
                type="date"
                value={yearForm.start_date}
                onChange={(event) => setYearForm({ ...yearForm, start_date: event.target.value })}
                required
              />
            </label>
            <label className="field">
              <span>تاريخ النهاية</span>
              <input
                type="date"
                value={yearForm.end_date}
                onChange={(event) => setYearForm({ ...yearForm, end_date: event.target.value })}
                required
              />
            </label>
            <label className="field checkbox-field">
              <input
                type="checkbox"
                checked={yearForm.is_active}
                onChange={(event) => setYearForm({ ...yearForm, is_active: event.target.checked })}
              />
              <span>السنة النشطة</span>
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit">
                إضافة سنة
              </button>
            </div>
          </form>
        )}

        <div className="table-card">
          <table className="table">
            <thead>
              <tr>
                <th>الاسم</th>
                <th>البداية</th>
                <th>النهاية</th>
                <th>الحالة</th>
                <th>الفصول</th>
                {canManage && <th />}
              </tr>
            </thead>
            <tbody>
              {years.length > 0 ? (
                years.map((year) => (
                  <tr key={year.id}>
                    <td>{year.name}</td>
                    <td>{year.start_date}</td>
                    <td>{year.end_date}</td>
                    <td>
                      {year.is_active ? (
                        <span className="badge badge-active">نشطة</span>
                      ) : (
                        <span className="badge">غير نشطة</span>
                      )}
                    </td>
                    <td>
                      <button
                        className="btn btn-small"
                        type="button"
                        onClick={() => void toggleTerms(year.id)}
                      >
                        {termsYearId === year.id ? "إخفاء" : "الفصول"}
                      </button>
                    </td>
                    {canManage && (
                      <td>
                        <button
                          className="btn btn-small btn-danger"
                          type="button"
                          onClick={() => void removeItem(`/academic-years/${year.id}`)}
                        >
                          حذف
                        </button>
                      </td>
                    )}
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={canManage ? 6 : 5} className="empty-cell">
                    لا توجد سنوات دراسية
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {termsYearId !== null && (
          <div className="terms-box">
            <h4>فصول سنة {yearName(termsYearId)}</h4>
            {canManage && (
              <form className="form-grid" onSubmit={(event) => void saveTerm(event)}>
                <label className="field">
                  <span>اسم الفصل</span>
                  <input
                    value={termForm.name}
                    onChange={(event) => setTermForm({ ...termForm, name: event.target.value })}
                    required
                    placeholder="الفصل الأول"
                  />
                </label>
                <label className="field">
                  <span>الترتيب</span>
                  <input
                    type="number"
                    min={1}
                    value={termForm.seq}
                    onChange={(event) => setTermForm({ ...termForm, seq: event.target.value })}
                    required
                  />
                </label>
                <label className="field">
                  <span>البداية</span>
                  <input
                    type="date"
                    value={termForm.start_date}
                    onChange={(event) =>
                      setTermForm({ ...termForm, start_date: event.target.value })
                    }
                    required
                  />
                </label>
                <label className="field">
                  <span>النهاية</span>
                  <input
                    type="date"
                    value={termForm.end_date}
                    onChange={(event) => setTermForm({ ...termForm, end_date: event.target.value })}
                    required
                  />
                </label>
                <div className="form-actions">
                  <button className="btn btn-primary" type="submit">
                    إضافة فصل
                  </button>
                </div>
              </form>
            )}
            <table className="table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>الاسم</th>
                  <th>من</th>
                  <th>إلى</th>
                  <th>الوزن</th>
                  {canManage && <th />}
                </tr>
              </thead>
              <tbody>
                {terms.length > 0 ? (
                  terms.map((term) => (
                    <tr key={term.id}>
                      <td>{term.seq}</td>
                      <td>{term.name}</td>
                      <td>{term.start_date}</td>
                      <td>{term.end_date}</td>
                      <td>{term.weight}</td>
                      {canManage && (
                        <td>
                          <button
                            className="btn btn-small btn-danger"
                            type="button"
                            onClick={() =>
                              void execute(async () => {
                                await apiFetch(`/terms/${term.id}`, { method: "DELETE" });
                                await loadTerms(termsYearId);
                              })
                            }
                          >
                            حذف
                          </button>
                        </td>
                      )}
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={canManage ? 6 : 5} className="empty-cell">
                      لا توجد فصول
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* ------------------------------------------------ الصفوف الدراسية */}
      <section className="card">
        <h3>الصفوف الدراسية</h3>
        {canManage && (
          <form className="form-grid" onSubmit={(event) => void saveLevel(event)}>
            <label className="field">
              <span>اسم الصف</span>
              <input
                value={levelForm.name}
                onChange={(event) => setLevelForm({ ...levelForm, name: event.target.value })}
                required
                placeholder="الصف الأول"
              />
            </label>
            <label className="field">
              <span>الترتيب</span>
              <input
                type="number"
                min={0}
                value={levelForm.seq}
                onChange={(event) => setLevelForm({ ...levelForm, seq: event.target.value })}
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit">
                إضافة صف
              </button>
            </div>
          </form>
        )}
        <div className="table-card">
          <table className="table">
            <thead>
              <tr>
                <th>الترتيب</th>
                <th>الصف</th>
                {canManage && <th />}
              </tr>
            </thead>
            <tbody>
              {levels.length > 0 ? (
                levels.map((level) => (
                  <tr key={level.id}>
                    <td>{level.seq}</td>
                    <td>{level.name}</td>
                    {canManage && (
                      <td>
                        <button
                          className="btn btn-small btn-danger"
                          type="button"
                          onClick={() => void removeItem(`/grade-levels/${level.id}`)}
                        >
                          حذف
                        </button>
                      </td>
                    )}
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={canManage ? 3 : 2} className="empty-cell">
                    لا توجد صفوف
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* ------------------------------------------------ الأقسام */}
      <section className="card">
        <h3>الأقسام</h3>
        {canManage && (
          <form className="form-grid" onSubmit={(event) => void saveSection(event)}>
            <label className="field">
              <span>السنة الدراسية</span>
              <select
                value={sectionForm.academic_year_id}
                onChange={(event) =>
                  setSectionForm({ ...sectionForm, academic_year_id: event.target.value })
                }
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
              <span>الصف</span>
              <select
                value={sectionForm.grade_level_id}
                onChange={(event) =>
                  setSectionForm({ ...sectionForm, grade_level_id: event.target.value })
                }
                required
              >
                <option value="">اختر الصف</option>
                {levels.map((level) => (
                  <option key={level.id} value={level.id}>
                    {level.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>اسم القسم</span>
              <input
                value={sectionForm.name}
                onChange={(event) => setSectionForm({ ...sectionForm, name: event.target.value })}
                required
                placeholder="أ"
              />
            </label>
            <label className="field">
              <span>السعة</span>
              <input
                type="number"
                min={1}
                value={sectionForm.capacity}
                onChange={(event) =>
                  setSectionForm({ ...sectionForm, capacity: event.target.value })
                }
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit">
                إضافة قسم
              </button>
            </div>
          </form>
        )}
        <div className="table-card">
          <table className="table">
            <thead>
              <tr>
                <th>القسم</th>
                <th>الصف</th>
                <th>السنة</th>
                <th>السعة</th>
                {canViewAttachments && <th />}
                {canManage && <th />}
              </tr>
            </thead>
            <tbody>
              {sections.length > 0 ? (
                sections.map((section) => (
                  <tr key={section.id}>
                    <td>{section.name}</td>
                    <td>{levelName(section.grade_level_id)}</td>
                    <td>{yearName(section.academic_year_id)}</td>
                    <td>{section.capacity ?? "—"}</td>
                    {canViewAttachments && (
                      <td>
                        <button
                          className="btn btn-small"
                          type="button"
                          onClick={() =>
                            setAttachmentsTarget({
                              type: "section",
                              id: section.id,
                              name: section.name,
                            })
                          }
                        >
                          مرفقات
                        </button>
                      </td>
                    )}
                    {canManage && (
                      <td>
                        <button
                          className="btn btn-small btn-danger"
                          type="button"
                          onClick={() => void removeItem(`/sections/${section.id}`)}
                        >
                          حذف
                        </button>
                      </td>
                    )}
                  </tr>
                ))
              ) : (
                <tr>
                  <td
                    colSpan={4 + (canViewAttachments ? 1 : 0) + (canManage ? 1 : 0)}
                    className="empty-cell"
                  >
                    لا توجد أقسام
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* ------------------------------------------------ المواد */}
      <section className="card">
        <h3>المواد</h3>
        {canManage && (
          <form className="form-grid" onSubmit={(event) => void saveSubject(event)}>
            <label className="field">
              <span>اسم المادة</span>
              <input
                value={subjectForm.name}
                onChange={(event) => setSubjectForm({ ...subjectForm, name: event.target.value })}
                required
                placeholder="الرياضيات"
              />
            </label>
            <label className="field">
              <span>الرمز</span>
              <input
                value={subjectForm.code}
                onChange={(event) => setSubjectForm({ ...subjectForm, code: event.target.value })}
                placeholder="MATH"
              />
            </label>
            <label className="field">
              <span>حصص أسبوعية</span>
              <input
                type="number"
                min={0}
                value={subjectForm.weekly_periods}
                onChange={(event) =>
                  setSubjectForm({ ...subjectForm, weekly_periods: event.target.value })
                }
              />
            </label>
            <label className="field">
              <span>الدرجة العظمى</span>
              <input
                type="number"
                min={1}
                value={subjectForm.max_mark}
                onChange={(event) =>
                  setSubjectForm({ ...subjectForm, max_mark: event.target.value })
                }
              />
            </label>
            <label className="field">
              <span>درجة النجاح</span>
              <input
                type="number"
                min={0}
                value={subjectForm.pass_mark}
                onChange={(event) =>
                  setSubjectForm({ ...subjectForm, pass_mark: event.target.value })
                }
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit">
                إضافة مادة
              </button>
            </div>
          </form>
        )}
        <div className="table-card">
          <table className="table">
            <thead>
              <tr>
                <th>المادة</th>
                <th>الرمز</th>
                <th>حصص</th>
                <th>الدرجة العظمى</th>
                <th>النجاح</th>
                {canViewAttachments && <th />}
                {canManage && <th />}
              </tr>
            </thead>
            <tbody>
              {subjects.length > 0 ? (
                subjects.map((subject) => (
                  <tr key={subject.id}>
                    <td>{subject.name}</td>
                    <td>{subject.code ?? "—"}</td>
                    <td>{subject.weekly_periods}</td>
                    <td>{subject.max_mark}</td>
                    <td>{subject.pass_mark}</td>
                    {canViewAttachments && (
                      <td>
                        <button
                          className="btn btn-small"
                          type="button"
                          onClick={() =>
                            setAttachmentsTarget({
                              type: "subject",
                              id: subject.id,
                              name: subject.name,
                            })
                          }
                        >
                          مرفقات
                        </button>
                      </td>
                    )}
                    {canManage && (
                      <td>
                        <button
                          className="btn btn-small btn-danger"
                          type="button"
                          onClick={() => void removeItem(`/subjects/${subject.id}`)}
                        >
                          حذف
                        </button>
                      </td>
                    )}
                  </tr>
                ))
              ) : (
                <tr>
                  <td
                    colSpan={5 + (canViewAttachments ? 1 : 0) + (canManage ? 1 : 0)}
                    className="empty-cell"
                  >
                    لا توجد مواد
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {attachmentsTarget && (
        <div className="modal-backdrop" onClick={() => setAttachmentsTarget(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="page-head">
              <h3 style={{ margin: 0 }}>مرفقات: {attachmentsTarget.name}</h3>
              <button className="btn" type="button" onClick={() => setAttachmentsTarget(null)}>
                إغلاق
              </button>
            </div>
            <AttachmentsPanel entityType={attachmentsTarget.type} entityId={attachmentsTarget.id} />
          </div>
        </div>
      )}
    </div>
  );
}
