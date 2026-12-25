export type LeaveStatus = "pending" | "approved" | "rejected";

export type StaffLeave = {
  id: number;
  staff_id: number;
  staff_name: string | null;
  leave_type: string;
  start_date: string;
  end_date: string;
  reason: string | null;
  status: LeaveStatus;
  decision_note: string | null;
};

export type StaffAttendanceRow = {
  staff_id: number;
  employee_no: string | null;
  full_name: string;
  job_title: string | null;
  status: "present" | "absent" | "late" | "excused" | null;
  notes: string | null;
};

export type StaffAttendanceSheet = {
  attendance_date: string;
  items: StaffAttendanceRow[];
};

export type PayrollItemOut = {
  id: number;
  staff_id: number;
  staff_name: string | null;
  employee_no: string | null;
  base_salary: number;
  bonuses: number;
  deductions: number;
  net: number;
  notes: string | null;
};

export type PayrollRunSummary = {
  id: number;
  month: string;
  status: string;
  total_net: number;
  items_count: number;
  journal_entry_id: number | null;
  approved_at: string | null;
  created_at: string | null;
};

export type PayrollRunOut = PayrollRunSummary & { items: PayrollItemOut[] };
