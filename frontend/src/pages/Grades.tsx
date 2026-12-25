import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiFetch } from "../api/client";
import Pagination from "../components/Pagination";
import type { Assessment, GradeConfig, GradeSheetRow, Section, Subject, Term } from "../api/types";
import { useAuth } from "../auth/AuthContext";

type Category = { id: number; name: string; seq: number; weight: number };

type Entry = {
  student_id: number;
  student_no: string;
  full_name: string;
  score: string | null;
};

type AssessmentWithEntries = Assessment & { entries: Entry[] };

type ResultsRow = {
  student_id: number;
  student_no: string;
  full_name: string;
  subject_id: number;
  subject_name: string;
  weighted_score: number | null;
  letter: string | null;
  is_pass: boolean | null;
};

const EMPTY_CONFIGS: GradeConfig[] = [];
const RESULTS_PAGE_SIZE = 50;

export default function Grades() {
  const { can } = useAuth();
  const canManage = can("grades.manage");

  const [years, setYears] = useState<{ id: number; name: string; is_active: boolean }[]>([]);
  const [sections, setSections] = useState<Section[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [terms, setTerms] = useState<Term[]>([]);
  const [yearId, setYearId] = useState("");
  const [termId, setTermId] = useState("");
  const [sectionId, setSectionId] = useState("");
  const [categories, setCategories] = useState<Category[]>([]);
  const [assessments, setAssessments] = useState<AssessmentWithEntries[]>([]);
  const [configs, setConfigs] = useState<GradeConfig[]>(EMPTY_CONFIGS);
  const [sheet, setSheet] = useState<GradeSheetRow[]>([]);
  const [results, setResults] = useState<ResultsRow[]>([]);
  const [resultsPage, setResultsPage] = useState(1);
  const [resultsTotal, setResultsTotal] = useState(0);

  const [categoryName, setCategoryName] = useState("امتحانات");
  const [categoryWeight, setCategoryWeight] = useState("100");
  const [assessmentName, setAssessmentName] = useState("");
  const [assessmentSubjectId, setAssessmentSubjectId] = useState("");
  const [assessmentMax, setAssessmentMax] = useState("100");
  const [assessmentPass, setAssessmentPass] = useState("50");
  const [scores, setScores] = useState<Record<number, string>>({});
  const [configLetter, setConfigLetter] = useState("A");
  const [configMin, setConfigMin] = useState("90");
  const [configMax, setConfigMax] = useState("100");

  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const showError = (err: unknown, fallback: string) =>
    setError(err instanceof Error ? err.message : fallback);

  const loadSubjects = useCallback(async () => {
    const data = await apiFetch<Subject[]>("/subjects");
    setSubjects(data);
    if (data.length > 0) setAssessmentSubjectId(String(data[0].id));
  }, []);

  const loadYears = useCallback(async () => {
    const data =
      await apiFetch<{ id: number; name: string; is_active: boolean }[]>("/academic-years");
    setYears(data);
    if (data.length > 0) {
      const active = data.find((item) => item.is_active) ?? data[0];
      setYearId(String(active.id));
    }
  }, []);

  const loadTerms = useCallback(async (year: string) => {
    setTerms([]);
    setTermId("");
    if (!year) return;
    const data = await apiFetch<Term[]>(`/academic-years/${year}/terms`);
    setTerms(data);
    if (data.length > 0) setTermId(String(data[0].id));
  }, []);

  const loadSections = useCallback(async (year: string) => {
    setSections([]);
    setSectionId("");
    if (!year) return;
    const data = await apiFetch<Section[]>(`/sections?academic_year_id=${year}`);
    setSections(data);
    if (data.length > 0) setSectionId(String(data[0].id));
  }, []);

  const loadConfig = useCallback(async () => {
    setConfigs(await apiFetch<GradeConfig[]>("/grade-configs"));
  }, []);

  const loadCategories = useCallback(async (term: string) => {
    setCategories([]);
    setAssessments([]);
    if (!term) return;
    const items = await apiFetch<Category[]>(`/terms/${term}/categories`);
    setCategories(items);
    // نحمّل التقييمات لكل فئة فورًا حتى لا تبقى القائمة فارغة
    for (const item of items) {
      try {
        const data = await apiFetch<Assessment[]>(`/categories/${item.id}/assessments`);
        setAssessments((current) => [
          ...current.filter((entry) => entry.category_id !== item.id),
          ...data.map((entry) => ({ ...entry, entries: [] })),
        ]);
      } catch (err) {
        showError(err, "تعذر تحميل التقييمات");
      }
    }
  }, []);

  const loadAssessments = useCallback(async (categoryId: number) => {
    const data = await apiFetch<Assessment[]>(`/categories/${categoryId}/assessments`);
    setAssessments((current) => {
      const entriesById = new Map(current.map((item) => [item.id, item.entries]));
      return [
        ...current.filter((item) => item.category_id !== categoryId),
        ...data.map((item) => ({ ...item, entries: entriesById.get(item.id) ?? [] })),
      ];
    });
  }, []);

  const loadSheet = useCallback(async (section: string, term: string, year: string) => {
    setSheet([]);
    if (!section || !term || !year) return;
    setSheet(
      await apiFetch<GradeSheetRow[]>(
        `/sections/${section}/grades?academic_year_id=${year}&term_id=${term}`,
      ),
    );
  }, []);

  const loadResults = useCallback(async (term: string, year: string, page = 1) => {
    setResults([]);
    if (!term || !year) return;
    const data = await apiFetch<{
      rows: ResultsRow[];
      total: number;
      page: number;
      page_size: number;
    }>(
      `/terms/${term}/results?academic_year_id=${year}&page=${page}&page_size=${RESULTS_PAGE_SIZE}`,
    );
    setResults(data.rows);
    setResultsTotal(data.total);
    setResultsPage(data.page);
  }, []);

  useEffect(() => {
    void loadYears().catch((err: unknown) => showError(err, "تعذر تحميل السنوات"));
  }, [loadYears]);

  useEffect(() => {
    void loadConfig().catch((err: unknown) => showError(err, "تعذر تحميل التقديرات"));
  }, [loadConfig]);

  useEffect(() => {
    void loadSubjects().catch((err: unknown) => showError(err, "تعذر تحميل المواد"));
  }, [loadSubjects]);

  useEffect(() => {
    if (!yearId) return;
    void loadSections(yearId).catch((err: unknown) => showError(err, "تعذر تحميل الأقسام"));
  }, [yearId, loadSections]);

  useEffect(() => {
    if (!yearId) return;
    void loadTerms(yearId).catch((err: unknown) => showError(err, "تعذر تحميل الفصول"));
  }, [yearId, loadTerms]);

  useEffect(() => {
    if (!termId) return;
    void loadCategories(termId).catch((err: unknown) => showError(err, "تعذر تحميل الفئات"));
  }, [termId, loadCategories]);

  // يحمّل درجات كل تقييم بعد تحميل القائمة
  useEffect(() => {
    if (assessments.length === 0) return;
    let cancelled = false;
    const load = async () => {
      for (const assessment of assessments) {
        if (assessment.entries.length > 0) continue;
        try {
          const data = await apiFetch<{ entries: Entry[] }>(`/assessments/${assessment.id}/grades`);
          if (cancelled) return;
          setAssessments((current) =>
            current.map((item) =>
              item.id === assessment.id ? { ...item, entries: data.entries } : item,
            ),
          );
        } catch (err) {
          if (!cancelled) showError(err, "تعذر تحميل درجات التقييم");
        }
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [assessments.map((item) => item.id).join(",")]);

  useEffect(() => {
    setResultsPage(1);
  }, [termId, yearId]);

  useEffect(() => {
    if (!termId || !yearId) {
      setSheet([]);
      setResults([]);
      setResultsTotal(0);
      return;
    }
    void loadSheet(sectionId, termId, yearId).catch((err: unknown) =>
      showError(err, "تعذر تحميل صفيف الدرجات"),
    );
  }, [termId, yearId, sectionId, loadSheet]);

  useEffect(() => {
    if (!termId || !yearId) return;
    void loadResults(termId, yearId, resultsPage).catch((err: unknown) =>
      showError(err, "تعذر تحميل النتائج"),
    );
  }, [termId, yearId, resultsPage, loadResults]);

  const subjectName = (id: number) => subjects.find((item) => item.id === id)?.name ?? `#${id}`;

  const addCategory = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (!termId) throw new Error("اختر الفصل الدراسي أولًا");
      await apiFetch(`/terms/${termId}/categories`, {
        method: "POST",
        body: JSON.stringify({
          name: categoryName,
          seq: categories.length + 1,
          weight: Number(categoryWeight),
        }),
      });
      setCategoryName("امتحانات");
      setCategoryWeight("100");
      await loadCategories(termId);
      setMessage("تمت إضافة فئة التقييم");
    } catch (err) {
      showError(err, "تعذر إضافة الفئة");
    } finally {
      setBusy(false);
    }
  };

  const addAssessment = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (categories.length === 0) throw new Error("أضف فئة تقييم أولًا");
      if (!assessmentSubjectId && subjects.length > 0) {
        // اختيار افتراضي: أول مادة متاحة لتسهيل الإدخال
        setAssessmentSubjectId(String(subjects[0].id));
      }
      await apiFetch(`/categories/${categories[0].id}/assessments`, {
        method: "POST",
        body: JSON.stringify({
          category_id: categories[0].id,
          subject_id: Number(assessmentSubjectId),
          name: assessmentName,
          max_mark: Number(assessmentMax),
          pass_mark: Number(assessmentPass),
        }),
      });
      setAssessmentName("");
      await loadAssessments(categories[0].id);
      setMessage("تمت إضافة التقييم");
    } catch (err) {
      showError(err, "تعذر إضافة التقييم");
    } finally {
      setBusy(false);
    }
  };

  const saveEntry = async (assessmentId: number) => {
    const target = assessments.find((item) => item.id === assessmentId);
    if (!target) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const entries = target.entries.map((entry) => ({
        student_id: entry.student_id,
        score: scores[entry.student_id] === "" ? null : Number(scores[entry.student_id]),
      }));
      await apiFetch(`/assessments/${assessmentId}/grades`, {
        method: "PUT",
        body: JSON.stringify({ entries }),
      });
      setScores({});
      // أعِد قراءة الدرجات من الخادم حتى تعرض الشبكة القيمة المحفوظة
      const refreshed = await apiFetch<{ entries: Entry[] }>(`/assessments/${assessmentId}/grades`);
      setAssessments((current) =>
        current.map((item) =>
          item.id === assessmentId ? { ...item, entries: refreshed.entries } : item,
        ),
      );
      setMessage("تم حفظ الدرجات");
    } catch (err) {
      showError(err, "تعذر حفظ الدرجات");
    } finally {
      setBusy(false);
    }
  };

  const saveConfig = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch("/grade-configs", {
        method: "POST",
        body: JSON.stringify({
          name: `تقدير ${configLetter}`,
          min_score: Number(configMin),
          max_score: Number(configMax),
          letter: configLetter,
        }),
      });
      await loadConfig();
      setMessage("تمت إضافة التقدير");
    } catch (err) {
      showError(err, "تعذر إضافة التقدير");
    } finally {
      setBusy(false);
    }
  };

  const deleteConfig = async (id: number, letter: string) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/grade-configs/${id}`, { method: "DELETE" });
      await loadConfig();
      setMessage(`تم حذف التقدير ${letter}`);
    } catch (err) {
      showError(err, "تعذر حذف التقدير");
    } finally {
      setBusy(false);
    }
  };

  const recalculate = async () => {
    if (!termId || !yearId) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const data = await apiFetch<{ updated: number; missing_grades: number }>(
        `/terms/${termId}/results/recalculate?academic_year_id=${yearId}`,
        { method: "POST" },
      );
      setMessage(`تمت إعادة الحساب: ${data.updated} نتيجة، ${data.missing_grades} بلا درجات كاملة`);
      await loadResults(termId, yearId, 1);
    } catch (err) {
      showError(err, "تعذر إعادة الحساب");
    } finally {
      setBusy(false);
    }
  };

  const entriesFor = (assessmentId: number) =>
    assessments.find((item) => item.id === assessmentId)?.entries ?? [];

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>الدرجات والنتائج</h2>
          <p className="muted">
            أنشئ فئات التقييم والاختبارات، رصد الدرجات، ثم احسب النتائج والعلامات.
          </p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      {message && <div className="success-box">{message}</div>}

      <section className="card">
        <h3>السنة والفصل والقسم</h3>
        <div className="form-grid">
          <label className="field">
            <span>السنة الدراسية</span>
            <select value={yearId} onChange={(event) => setYearId(event.target.value)}>
              <option value="">اختر السنة</option>
              {years.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>الفصل الدراسي</span>
            <select value={termId} onChange={(event) => setTermId(event.target.value)}>
              <option value="">اختر الفصل</option>
              {terms.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>القسم</span>
            <select value={sectionId} onChange={(event) => setSectionId(event.target.value)}>
              <option value="">اختر القسم</option>
              {sections.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      </section>

      <section className="card">
        <h3>توزيع التقديرات</h3>
        <form className="form-grid" onSubmit={(event) => void saveConfig(event)}>
          <label className="field">
            <span>رمز التقدير</span>
            <input
              value={configLetter}
              maxLength={10}
              onChange={(event) => setConfigLetter(event.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>من الدرجة</span>
            <input
              type="number"
              min={0}
              max={100}
              value={configMin}
              onChange={(event) => setConfigMin(event.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>إلى الدرجة</span>
            <input
              type="number"
              min={0}
              max={100}
              value={configMax}
              onChange={(event) => setConfigMax(event.target.value)}
              required
            />
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit" disabled={busy}>
              إضافة تقدير
            </button>
          </div>
        </form>
        {configs.length > 0 ? (
          <ul className="hint-list">
            {configs.map((item) => (
              <li key={item.id}>
                {item.letter} — من {item.min_score} إلى {item.max_score}
                {item.label_ar ? ` (${item.label_ar})` : ""}
                {canManage && (
                  <button
                    className="btn btn-small btn-danger"
                    type="button"
                    disabled={busy}
                    onClick={() => void deleteConfig(item.id, item.letter)}
                  >
                    حذف
                  </button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <div className="muted">
            لا توجد تقديرات. أضف تقديرًا مثل A من 90 إلى 100، وإلا لن تظهر علامات في النتائج.
          </div>
        )}
      </section>

      {canManage && (
        <>
          <section className="card">
            <h3>فئات التقييم</h3>
            <form className="form-grid" onSubmit={(event) => void addCategory(event)}>
              <label className="field">
                <span>اسم الفئة</span>
                <input
                  value={categoryName}
                  onChange={(event) => setCategoryName(event.target.value)}
                  required
                  minLength={2}
                />
              </label>
              <label className="field">
                <span>الوزن (٪)</span>
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={categoryWeight}
                  onChange={(event) => setCategoryWeight(event.target.value)}
                />
              </label>
              <div className="form-actions">
                <button className="btn btn-primary" type="submit" disabled={busy}>
                  إضافة فئة
                </button>
              </div>
            </form>
            <ul className="hint-list">
              {categories.map((item) => (
                <li key={item.id}>
                  {item.name} — وزن {item.weight}%
                </li>
              ))}
            </ul>
          </section>

          <section className="card">
            <h3>اختبار أو مهمة</h3>
            <form className="form-grid" onSubmit={(event) => void addAssessment(event)}>
              <label className="field">
                <span>المادة</span>
                <select
                  value={assessmentSubjectId}
                  onChange={(event) => setAssessmentSubjectId(event.target.value)}
                  required
                >
                  <option value="">اختر المادة</option>
                  {subjects.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>اسم التقييم</span>
                <input
                  value={assessmentName}
                  onChange={(event) => setAssessmentName(event.target.value)}
                  required
                  minLength={2}
                />
              </label>
              <label className="field">
                <span>الدرجة العظمى</span>
                <input
                  type="number"
                  min={0}
                  value={assessmentMax}
                  onChange={(event) => setAssessmentMax(event.target.value)}
                />
              </label>
              <label className="field">
                <span>درجة النجاح</span>
                <input
                  type="number"
                  min={0}
                  value={assessmentPass}
                  onChange={(event) => setAssessmentPass(event.target.value)}
                />
              </label>
              <div className="form-actions">
                <button className="btn btn-primary" type="submit" disabled={busy}>
                  إضافة التقييم
                </button>
              </div>
            </form>
          </section>
        </>
      )}

      <section className="card">
        <h3>التقييمات في الفصل</h3>
        {assessments.length === 0 ? (
          <div className="muted">لا توجد تقييمات بعد.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>التقييم</th>
                  <th>المادة</th>
                  <th>الدرجة العظمى</th>
                  <th>درجة النجاح</th>
                  <th>الحالة</th>
                </tr>
              </thead>
              <tbody>
                {assessments.map((item) => (
                  <tr key={item.id}>
                    <td>{item.name}</td>
                    <td>{subjectName(item.subject_id)}</td>
                    <td>{item.max_mark}</td>
                    <td>{item.pass_mark}</td>
                    <td>{item.is_published ? "منشور" : "مسودة"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {canManage && assessments.length > 0 && (
        <section className="card">
          <h3>رصد الدرجات</h3>
          {assessments.map((assessment) => (
            <div key={assessment.id} style={{ marginBottom: 16 }}>
              <strong>
                {assessment.name} ({subjectName(assessment.subject_id)})
              </strong>
              <div className="table-card" style={{ marginTop: 8 }}>
                <table className="table">
                  <thead>
                    <tr>
                      <th>الطالب</th>
                      <th>الدرجة</th>
                    </tr>
                  </thead>
                  <tbody>
                    {entriesFor(assessment.id).map((entry) => (
                      <tr key={entry.student_id}>
                        <td>
                          {entry.student_no} — {entry.full_name}
                        </td>
                        <td>
                          <input
                            type="number"
                            min={0}
                            max={assessment.max_mark}
                            value={scores[entry.student_id] ?? ""}
                            onChange={(event) =>
                              setScores((current) => ({
                                ...current,
                                [entry.student_id]: event.target.value,
                              }))
                            }
                            style={{ width: 120 }}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="form-actions">
                <button
                  className="btn btn-primary btn-small"
                  type="button"
                  disabled={busy}
                  onClick={() => void saveEntry(assessment.id)}
                >
                  حفظ درجات {assessment.name}
                </button>
              </div>
            </div>
          ))}
        </section>
      )}

      <section className="card">
        <h3>صفيف درجات القسم</h3>
        {sheet.length === 0 ? (
          <div className="muted">لا توجد طلاب مسجلون في هذا القسم لهذا الفصل.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>رقم الطالب</th>
                  <th>الاسم</th>
                  {assessments.map((item) => (
                    <th key={item.id}>{item.name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sheet.map((row) => (
                  <tr key={row.student_id}>
                    <td>{row.student_no}</td>
                    <td>{row.full_name}</td>
                    {assessments.map((item) => (
                      <td key={item.id}>{row.assessments[String(item.id)] ?? "—"}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h3>نتائج الفصل</h3>
        <div className="form-actions">
          <button
            className="btn btn-primary"
            type="button"
            disabled={busy}
            onClick={() => void recalculate()}
          >
            {busy ? "جارٍ الحساب..." : "إعادة حساب النتائج"}
          </button>
        </div>
        {results.length === 0 ? (
          <div className="muted">لا توجد نتائج محسوبة بعد.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>الطالب</th>
                  <th>المادة</th>
                  <th>الدرجة المرجّحة</th>
                  <th>التقدير</th>
                  <th>نجاح</th>
                </tr>
              </thead>
              <tbody>
                {results.map((row, index) => (
                  <tr key={`${row.student_id}-${row.subject_id}-${index}`}>
                    <td>
                      {row.student_no} — {row.full_name}
                    </td>
                    <td>{row.subject_name}</td>
                    <td>{row.weighted_score ?? "—"}</td>
                    <td>{row.letter ?? "—"}</td>
                    <td>{row.is_pass === false ? "راسب" : "ناجح"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination
              page={resultsPage}
              pageSize={RESULTS_PAGE_SIZE}
              total={resultsTotal}
              onPageChange={setResultsPage}
            />
          </div>
        )}
      </section>
    </div>
  );
}
