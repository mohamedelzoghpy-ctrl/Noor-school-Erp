export type StudentOption = { id: number; student_no: string; full_name: string };
export type UserOption = { id: number; username: string; full_name: string };

export const studentLabel = (student: StudentOption) =>
  `${student.student_no} — ${student.full_name}`;
export const userLabel = (user: UserOption) => `${user.full_name} (${user.username})`;
