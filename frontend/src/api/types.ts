export type ApiPage<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type School = {
  id: number;
  name: string;
  code: string;
  timezone: string;
};

export type Me = {
  id: number;
  school_id: number;
  username: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  role_id: number | null;
  role_code: string | null;
  role_name: string | null;
  is_active: boolean;
  must_change_password: boolean;
  permissions: string[];
  school: School;
};

export type AuthResponse = {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: Me;
};

export type AcademicYear = {
  id: number;
  name: string;
  start_date: string;
  end_date: string;
  is_active: boolean;
};

export type Term = {
  id: number;
  academic_year_id: number;
  name: string;
  seq: number;
  start_date: string;
  end_date: string;
  weight: number;
};

export type GradeLevel = {
  id: number;
  name: string;
  seq: number;
};

export type Section = {
  id: number;
  academic_year_id: number;
  grade_level_id: number;
  name: string;
  capacity: number | null;
};

export type Subject = {
  id: number;
  grade_level_id: number | null;
  name: string;
  code: string | null;
  weekly_periods: number;
  max_mark: number;
  pass_mark: number;
};

export type Student = {
  id: number;
  student_no: string;
  full_name: string;
  birth_date: string | null;
  gender: string | null;
  national_id: string | null;
  status: string;
  admission_date: string | null;
  notes: string | null;
};

export type Staff = {
  id: number;
  full_name: string;
  employee_no: string | null;
  job_title: string | null;
  phone: string | null;
  is_active: boolean;
};

export type Period = {
  id: number;
  seq: number;
  name: string | null;
  start_time: string | null;
  end_time: string | null;
};

export type TimetableSlot = {
  id: number;
  section_id: number;
  day_of_week: number;
  period_no: number;
  subject_id: number;
  staff_id: number | null;
};

export type AttendanceStatus = "present" | "absent" | "late" | "excused";

export type AttendanceSheetRow = {
  student_id: number;
  student_no: string;
  full_name: string;
  roll_no: string | null;
  status: AttendanceStatus | null;
  reason: string | null;
};

export type AttendanceSheet = {
  section_id: number;
  attendance_date: string;
  period_no: number;
  items: AttendanceSheetRow[];
};

export type Category = {
  id: number;
  academic_year_id: number;
  term_id: number;
  name: string;
  seq: number;
  weight: number;
};

export type Assessment = {
  id: number;
  academic_year_id: number;
  term_id: number;
  category_id: number;
  subject_id: number;
  code: string | null;
  name: string;
  assessment_type: string;
  max_mark: number;
  pass_mark: number;
  is_published: boolean;
  assessment_date: string | null;
};

export type GradeConfig = {
  id: number;
  name: string;
  min_score: number;
  max_score: number;
  letter: string;
  label_ar: string | null;
};

export type GradeSheetRow = {
  student_id: number;
  student_no: string;
  full_name: string;
  section_id: number | null;
  assessments: Record<string, number | null>;
  total: number | null;
  max_total: number | null;
};

export type ResultsRow = {
  student_id: number;
  student_no: string;
  full_name: string;
  subject_id: number;
  subject_name: string;
  weighted_score: number | null;
  letter: string | null;
  is_pass: boolean | null;
};

export type FeeItem = {
  id: number;
  academic_year_id: number;
  grade_level_id: number | null;
  section_id: number | null;
  name: string;
  amount: number;
  is_recurring: boolean;
  is_active: boolean;
  description: string | null;
};

export type FeePlanItem = { id: number; fee_item_id: number; quantity: number };

export type FeePlan = {
  id: number;
  academic_year_id: number;
  grade_level_id: number | null;
  section_id: number | null;
  name: string;
  is_active: boolean;
  items: FeePlanItem[];
};

export type Installment = {
  id: number;
  invoice_id: number;
  seq: number;
  due_date: string;
  amount: number;
  paid_amount: number;
  remaining: number;
};

export type InvoiceLine = {
  id: number;
  fee_item_id: number | null;
  description: string;
  quantity: number;
  unit_price: number;
  total: number;
};

export type Invoice = {
  id: number;
  number: string;
  student_id: number;
  enrollment_id: number;
  academic_year_id: number;
  term_id: number;
  issue_date: string;
  due_date: string;
  status: "issued" | "paid" | "partially_paid" | "voided";
  notes: string | null;
  total: number;
  paid_total: number;
  voided_at: string | null;
  voided_reason: string | null;
  lines: InvoiceLine[];
  installments: Installment[];
};

export type InvoiceSummary = {
  id: number;
  number: string;
  student_id: number;
  student_no: string;
  full_name: string;
  academic_year_id: number;
  term_id: number;
  status: "issued" | "paid" | "partially_paid" | "voided";
  total: number;
  paid_total: number;
  due_date: string;
  voided_at: string | null;
  voided_reason: string | null;
};

export type JournalLine = {
  id: number;
  account_code: string;
  account_name: string;
  debit: number;
  credit: number;
};

export type JournalEntry = {
  id: number;
  number: string;
  entry_date: string;
  kind: "payment" | "expense" | "other" | "reversal";
  memo: string | null;
  total_debit: number;
  total_credit: number;
  lines: JournalLine[];
};
