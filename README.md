# School ERP

ERP مستقل لإدارة مدرسة (50,000 طالب): الطلاب، الحضور، الدرجات، الرسوم، الموظفون، النقل.

| الجزء | التقنية | المجلد |
|---|---|---|
| الخادم | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 | [`backend/`](backend/) |
| الواجهة | React 18, TypeScript, Vite | [`frontend/`](frontend/) |
| خدمات مساعدة | Redis 7 (طابور RQ وحد الطلبات) | `docker-compose.yml` |

## البدء السريع

```bash
cp .env.example .env      # عدّل كلمات المرور والقيم
make up                   # بناء وتشغيل كل الخدمات
```

- الواجهة: http://localhost:5174
- الـ API: http://localhost:8001
- توثيق الـ API: http://localhost:8001/docs
- فحص الصحة: http://localhost:8001/api/v1/health
- PostgreSQL من الجهاز: localhost:5433 · Redis: localhost:6380

المنافذ مختارة بعيدة عن منافذ مشاريع أخرى على الجهاز (5432/6379/8000/5173).

عند تشغيل الخادم يُطبَّق الترحيل الأول تلقائيًا (`alembic upgrade head`).

## الإنتاج والنشر

```bash
cp .env.example .env   # اضبط ENVIRONMENT=production وJWT_SECRET قويًا وCORS_ORIGINS صريحًا وPAYMENT_PROVIDER وPAYMENT_WEBHOOK_SECRET
./scripts/deploy.sh    # فحص البيئة ← نسخة احتياطية ← بناء ← تشغيل ← انتظار الصحة
```

- لا تستخدم `docker-compose.yml` في الإنتاج (فيه `--reload` وVite dev).
- للإنتاج بديلًا عن السكربت: `docker compose -f docker-compose.prod.yml up -d --build`. الترحيلات تُطبَّق تلقائيًا (`alembic upgrade head`) قبل إقلاع الـ API.
- الخادم يستخدم صورة إنتاجية أخف (`backend/Dockerfile.prod`): تعتمد `requirements.txt` فقط، وتعمل بمستخدم غير جذر.
- الواجهة تُبنى (`npm ci && npm run build`) وتُخدَم بـ Nginx مع ضغط gzip، وترويسات أمان، وتخزين مؤقت طويل للأصول، و`/healthz`، وحد رفع 12MB، ومهلة وكيل 120 ثانية. `docker-compose.prod.yml` يمرّر `/api/` إلى الـ API.
- كل الخدمات لها `healthcheck` و`restart: unless-stopped` وسياسة سجلات (`json-file`، 10MB × 5 ملفات) و`no-new-privileges`. الـ API يفحص `/api/v1/health/live`، و`web` يفحص `/healthz`، و`worker` يتحقق من بقاء عملية `rq` (لأن صورة الخادم تحمل فحص الـ API). `deploy.sh` يتحقق من كل الخدمات المطلوبة (`db redis api worker web`، قابلة للتغيير عبر `REQUIRED_SERVICES`) ويشترط أن تكون كلها `running` و`healthy`، ثم يتأكد أن `/api/v1/health` يرجع 200، وإلا يفشل النشر. `GET /api/v1/health` يرجع 503 عند تدهور قاعدة البيانات حتى تلتقطه المراقبة.
- متغيرات إضافية للحزمة: `ENV_FILE` (افتراضي `.env`)، `WEB_BIND` (اجعلها `127.0.0.1` خلف وكيل HTTPS)، `WEB_PORT` (افتراضي 80)، `API_WORKERS` (افتراضي 2).
- `/docs` و`/redoc` و`/openapi.json` معطّلة تلقائيًا عند `ENVIRONMENT=production`.

### HTTPS ووكيل عكسي

- لا تُنشر الحزمة مباشرة على الإنترنت بدون HTTPS. ضع وكيلًا عكسيًا (Caddy أو Nginx أو Traefik) أمامها.
- مثال Caddy جاهز مع HTTPS تلقائي: [`deploy/Caddyfile.example`](deploy/Caddyfile.example). اجعل `WEB_BIND=127.0.0.1` ثم شغّل Caddy على المنفذين 80/443.
- أضف عنوان الوكيل إلى `TRUSTED_PROXIES` في `.env` (مثل `172.18.0.1`) حتى يقرأ الخادم `X-Forwarded-For` الحقيقي لتحديد معدل الدخول.

### النسخ الاحتياطي والاستعادة

- نسخة يدوية: `./scripts/backup_db.sh backup [file.sql.gz]` (أو `BACKUP_DIR=/var/backups/school-erp BACKUP_KEEP_DAYS=14 ./scripts/backup_db.sh backup`). ينشئ السكربت ملفين: قاعدة البيانات `school_erp_*.sql.gz` والمرفقات `uploads_*.tar.gz` معًا. يستخدم `pg_dump`/`psql` المحلي إن وُجدا (`BACKUP_MODE=direct`)، وإلا ينفّذ الأوامر داخل حاويتي `db` و`api` عبر Compose (`BACKUP_MODE=docker`، والافتراضي `auto`). يتحقق من سلامة الملفين (`gzip -t` و`tar -tzf`) ويحذف الملفات المؤقتة عند الفشل. ملفات المرفقات المصدر افتراضيًا `UPLOADS_DIR` (أو `/app/uploads` داخل `api`).
- التشفير: عيّن `BACKUP_PASSPHRASE` ليُشفَّر كل ملف بـ openssl AES-256-CBC (PBKDF2) ويُحفظ بامتداد `.enc`. الاستعادة تحتاج نفس العبارة، وعبارة خاطئة أو ملفًا معدّلًا يرفضه السكربت.
- استعادة قاعدة البيانات: `./scripts/backup_db.sh restore backup.sql.gz[.enc]` (يتحقق من السلامة أولًا).
- استعادة المرفقات: `./scripts/backup_db.sh restore-uploads uploads_*.tar.gz[.enc]`.
- `deploy.sh` يأخذ نسخة تلقائيًا من قاعدة البيانات والمرفقات (مشفّرة إن كان `BACKUP_PASSPHRASE` مضبوطًا) قبل كل نشر، ويلغي النشر إذا فشلت النسخة.
- جدولة يومية عبر cron مع نسخ خارج الخادم:
  ```cron
  30 2 * * * cd /opt/school-erp && BACKUP_DIR=/var/backups/school-erp BACKUP_KEEP_DAYS=14 BACKUP_PASSPHRASE="$(cat /etc/school-erp-backup.key)" ./scripts/backup_db.sh backup >> /var/log/school-erp-backup.log 2>&1
  45 2 * * * rclone copy /var/backups/school-erp remote:school-erp-backups >> /var/log/school-erp-backup.log 2>&1
  ```
- احفظ `BACKUP_PASSPHRASE` خارج الخادم في مكان آمن، واحفظ النسخ المشفّرة خارج الخادم (rclone/scp)، وجرّب استعادة كاملة دوريًا على قاعدة اختبارية.

### المراقبة والتشخيص

- فحص الصحة: `GET /api/v1/health/live` (داخل الحاوية `http://localhost:8000`) و`GET /healthz` على Nginx. اربط مراقبًا خارجيًا (مثل UptimeRobot أو Healthchecks) بهما.
- الحالة: `docker compose -f docker-compose.prod.yml ps` (يظهر صحة الخدمات في CI/deploy).
- السجلات: `docker compose -f docker-compose.prod.yml logs -f api web worker` (تُقصّ تلقائيًا حسب سياسة السجلات).
- الترقية: `git pull` ثم `./scripts/deploy.sh` (نسخة احتياطية ثم بناء ثم ترحيل ثم صحة). التراجع: `git checkout <commit سابق>` ثم `./scripts/deploy.sh` مع ملاحظة أن التراجع عن ترحيل قاعدة البيانات يحتاج استعادة النسخة الاحتياطية.
- CI (`.github/workflows/ci.yml`) يشمل مهمة `deploy-config` تتحقق من صلاحية `docker-compose.prod.yml`، وتبني صورتي الإنتاج، وتفحص إعداد Nginx.

## أوامر شائعة

```bash
make up            # بناء وتشغيل
make logs          # متابعة سجلات api و web
make down          # إيقاف
make migrate       # تطبيق الترحيلات
make revision m="اسم"   # ترحيل جديد (autogenerate)
make test          # اختبارات الخادم + lint/format/test/build للواجهة
make lint          # ruff + eslint + prettier
make coverage      # تغطية الخادم (pytest-cov) وتغطية الواجهة (Vitest v8)
```

## الترحيلات

| الترحيل | الجداول |
|---|---|
| `0001_core` | `schools`, `roles`, `permissions`, `role_permissions`, `users`, `audit_logs` |
| `0002_auth_tokens` | `refresh_tokens` (رموز تحديث قابلة للإلغاء والتدوير) |
| `0003_academic_students` | `academic_years`, `terms`, `grade_levels`, `sections`, `subjects`, `guardians`, `students`, `student_guardians`, `enrollments` |
| `0004_timetable_attendance` | `staff`, `periods`, `timetable_slots`, `attendance_records` (مقسّم حسب السنة الميلادية في PostgreSQL: 10 أقسام 2024–2033) + منح الصلاحيات الجديدة للمدارس القائمة |
| `0005_grades` | `assessment_categories`, `assessments`, `grades`, `grade_configs`, `term_results` + منح `grades.view/manage` |
| `0006_drop_entered_by` | حذف عمود `grades.entered_by` غير مستخدم |
| `0007_fees_accounting` | `fee_items`, `fee_plans`, `fee_plan_items`, `invoices`, `invoice_lines`, `installments`, `journal_entries`, `journal_lines` + منح `fees.*` و`accounting.*` |
| `0008_invoice_void` | أعمدة `invoices.voided_at/voided_reason` و`journal_entries.invoice_id/reversal_of_id` + تعبئة ربط قيود الدفع القديمة |
| `0009_staff_transport_inventory_portal` | `staff`, `staff_attendance`, `staff_leaves`, `payroll_runs`, `payroll_items`, `buses`, `transport_routes`, `transport_stops`, `transport_assignments`, `inventory_items`, `inventory_movements`, `notifications`, `notification_templates` (توسيع `alembic_version.version_num` إلى String(40)) |
| `0010_performance_indexes` | فهارس إضافية على `students`, `enrollments`, `invoices`, `journal_entries`, `attendance_records`, `grades`, `notifications` |
| `0011_attachments` | جدول `attachments` لتخزين مرفقات (صور/مستندات) مرتبط بكيان |
| `0012_payments` | جدول `payments` لدفعات البوابة (مزود mock/webhook): school_id, invoice_id, amount, currency, provider, provider_ref, status, checkout_url, created_at, completed_at, created_by |
| `0013_token_version` | عمود `users.token_version` لإبطال رموز الوصول فور تسجيل الخروج/تغيير كلمة المرور/إيقاف الحساب |
| `0014_perf_indexes_wave2` | فهارس أداء للموجة 2: `journal_entries(school_id, entry_date)`, `invoices(school_id, academic_year_id, status)`, `invoices(school_id, student_id)`, `installments(invoice_id, seq)`, `term_results(term_id, student_id)`, `grades(assessment_id, student_id)`, `inventory_movements(item_id, id)`, `transport_assignments(school_id, route_id)` |
| `0015_expenses_payroll_bonuses` | جدول `expenses` للمصروفات العامة (مع قيد محاسبي متوازن) + عمود `payroll_items.bonuses` للمكافآت |

## المصادقة والصلاحيات

- تسجيل الدخول: JWT (وصول 30 دقيقة) + Refresh Token (7 أيام، يُدوّر عند الاستخدام ويُلغى عند الخروج).
- جلسة المتصفح في كوكيز HttpOnly: `school_erp_access` (المسار `/`) و`school_erp_refresh` (المسار `/api/v1/auth`) بكوكي `HttpOnly` و`SameSite=lax` و`Secure` في الإنتاج، مع كوكي `school_erp_csrf` (يقرأه JavaScript). كل طلب تغيير (POST/PUT/PATCH/DELETE) بكوكي يحتاج ترويسة `X-CSRF-Token` مطابقة لكوكي CSRF (حماية CSRF بطريقة double-submit) وإلا 403. الواجهة لا تخزن أي رمز في `localStorage` (فقط مؤشر جلسة غير سري). ترويسة `Authorization: Bearer` ما زالت مقبولة لعملاء الـ API والأدوات.
- كل توكن يحمل `ver` (نسخة `users.token_version`): تسجيل الخروج، تغيير كلمة المرور، إعادة تعيينها من الإدارة، أو إيقاف الحساب ترفع النسخة فتُرفض كل رموز الوصول القديمة فورًا.
- إعادة استخدام Refresh Token مُدوَّر (أو ملغى) تُعتبر سرقة محتملة: تُلغى كل جلسات المستخدم وتُرفع نسخته.
- تغيير كلمة المرور إلزامي للمستخدمين الجدد/حسابات البوابة (`must_change_password`): كل المسارات تُرجع 403 برأس `X-Password-Change-Required: 1` عدا `/auth/me` و`/auth/change-password` و`/auth/logout`. كلمة المرور 8 أحرف على الأقل.
- حماية من التخمين: بعد 10 محاولات دخول فاشلة لنفس (الحساب + IP) خلال 15 دقيقة تُرجع المحاولات التالية 429 مع `Retry-After`، ويُصفَّر العداد بعد نجاح الدخول. `X-Forwarded-For`/`X-Real-IP` لا يُوثق بهما إلا إذا كان اتصال الوكيل من `TRUSTED_PROXIES` (IPs/CIDRs مفصولة بفواصل).
- `POST /api/v1/auth/change-password` (`current_password`, `new_password`) يغيّر كلمة المرور ذاتيًا ويُلغي كل الجلسات السابقة ويعيد زوج رموز جديدًا.
- الصلاحيات بصيغة `module.action`: `users.view/manage`، `academic.view/manage`، `students.view/manage`، `timetable.view/manage`، `attendance.view/manage`، `grades.view/manage`، `fees.view/manage`، `accounting.view/manage`، `staff.view/manage`، `payroll.view/manage`، `transport.view/manage`، `inventory.view/manage`، `reports.view`، `notifications.manage`، `portal.access`.
- عند أول تشغيل: `GET /api/v1/auth/bootstrap/status` يرجع `needs_setup: true`، ثم `POST /api/v1/auth/bootstrap` ينشئ المدرسة والمدير العام.
- الأدوار النظامية التي تنشأ مع المدرسة: `admin`، `registrar`، `teacher`، `accountant`، `guardian`.
- كل عملية إنشاء/تعديل/حذف تُسجّل في `audit_logs`.

## المسارات الرئيسية

| المجموعة | المسارات |
|---|---|
| المصادقة | `/api/v1/auth/bootstrap/status`, `/bootstrap`, `/login`, `/refresh`, `/logout`, `/change-password`, `/me` |
| المستخدمون | `/api/v1/users` (قائمة، إنشاء، تعديل)، `/api/v1/users/roles` |
| الأكاديمي | `/api/v1/academic-years`, `/academic-years/{id}/terms`, `/terms/{id}`, `/grade-levels`, `/sections`, `/subjects` |
| الطلاب | `/api/v1/students` (بحث وصفحات)، `/students/{id}`, `/students/{id}/guardians`, `/guardians`, `/enrollments` |
| المعلمون والحصص | `/api/v1/staff`, `/api/v1/periods` |
| الجدول | `GET/PUT /api/v1/timetable?section_id=` (استبدال كامل للقسم مع كشف تعارض المعلم) |
| الحضور | `GET/PUT /api/v1/attendance` (كشف القسم وحفظ جماعي upsert)، `GET /api/v1/attendance/summary` |
| الرسوم والمحاسبة | `/fee-items`, `/fee-plans`, `/invoices` (و`/invoices/{id}/pay`)، `/journal-entries`، `/expenses` (مصروفات بقيد متوازن)، `/accounting/trial-balance`، `/accounting/ledger` |
| الدرجات | `/terms/{id}/categories`, `/categories/{id}/assessments`, `PUT /assessments/{id}/grades` (رصد جماعي)، `/sections/{id}/grades` (صفيف القسم)، `/grade-configs` (التقديرات)، `/terms/{id}/results/recalculate`, `/terms/{id}/results` (النتائج) |
| الموارد البشرية | `/api/v1/staff`، `/api/v1/hr/attendance` (كشف وحفظ جماعي)، `/api/v1/hr/leaves`، `/api/v1/hr/payroll-runs` (إنشاء/تعديل/اعتماد/حذف)، الموافقة تنشئ قيدًا محاسبيًا متوازنًا؛ المكافآت عبر `bonuses` وخصم الغياب التلقائي (أساسي ÷ 30 لكل يوم غياب) |
| النقل | `/api/v1/transport/buses`، `/transport/routes` (مع محطات)، `/transport/assignments` (تسجيل طالب في خط) |
| المخزون | `/api/v1/inventory/items`، `/inventory/movements` (دخول/خروج مع حماية الرصيد) |
| التقارير | `/api/v1/reports/dashboard`، `/reports/attendance`، `/reports/fees`، `/reports/results`، `/export` (CSV بترميز UTF-8 مع BOM)، `/attendance|fees|results/excel` و`/pdf`، و`/report-card/pdf` (بطاقة تقرير الطالب) |
| الإشعارات | `/api/v1/notifications`، `/notifications/unread-count`، `/notifications/{id}/read`، `/notifications/read-all` |
| البوابة | `/api/v1/portal/me`، `/portal/guardians/{id}/portal-account` (إنشاء حساب ولي أمر)، `/portal/students/{id}/grades|attendance|invoices`، `/portal/invoices/{id}/pay-online` (مزود mock للتطوير)، `/portal/payments/{ref}/mock-complete` (POST، للتطوير فقط وبجلسة مالك الدفع) |

## بيانات التطوير الحالية

قاعدة التطوير تحتوي مدرسة تجريبية من اختبار التشغيل:

- رمز المدرسة: `NOOR`
- المدير العام: `admin` / `admin123`
- معلم تجريبي: `teacher1` / `admin123`
- محاسب تجريبي: `accountant1` / `admin123`

غيّر كلمات المرور قبل أي استخدام حقيقي.

## التطوير المحلي بدون Docker

```bash
# الخادم
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://school_erp:school_erp@localhost:5433/school_erp
alembic upgrade head
uvicorn app.main:app --reload

# الواجهة
cd frontend
npm install
npm run dev
```

## صفحات الواجهة

- `/students`، `/academic`، `/timetable`، `/attendance`، `/grades`، `/fees`، `/accounting` (المصروفات وميزان المراجعة ودفتر الأستاذ)، `/hr` (الموظفون والرواتب والمكافآت)، `/transport`، `/inventory`، `/reports`، `/notifications`، `/portal`، `/audit`، `/users`، `/change-password`. كل الصفحات مقيّدة بالصلاحيات عبر `RequirePermission`.

## الأداء والترقيم (الموجة 2)

- **ترقيم القوائم:** القوائم التالية تدعم `page` و`page_size` (افتراضي 100، أقصى 500) مع إبقاء شكل الرد القديم (مصفوفة JSON) وإرسال `X-Total-Count` و`X-Page` و`X-Page-Size` في الترويسات:
  `GET /students` (يدعم `search`)، `GET /invoices`، `GET /journal-entries`، `GET /hr/payroll-runs`، `GET /transport/assignments`، `GET /inventory/items`، `GET /inventory/movements` (يقبل `limit` كاسم قديم لـ `page_size`).
  نتائج الفصول `GET /terms/{id}/results` تُرجع كائنًا فيه `rows`, `total`, `page`, `page_size`.
- **إزالة N+1:** الفواتير تُحمَّل سطورها وأقساطها بـ `selectinload` في قوائم الفواتير والبوابة، والقيود تُحمَّل سطورها بـ `selectinload`، وقوائم الرواتب تحسب العدادات لصفحة واحدة فقط بدل الاستعلام لكل مسير.
- **إعادة حساب النتائج:** `_compute_term_results` تقرأ الدرجات والنتائج الموجودة دفعة واحدة وتكتب بـ `executemany` على دفعات 1000.
- **التقارير:** تقرير الحضور يرفض نطاقًا أطول من `REPORT_MAX_RANGE_DAYS` (افتراضي 366 يومًا) أو نطاقًا معكوسًا بـ 422. تصدير CSV يتدفق على دفعات 500 صف بلا تحميل كامل في الذاكرة. تصدير Excel/PDF يُرفض بـ 422 إذا تجاوز `EXPORT_MAX_ROWS` (افتراضي 50000)، وملف Excel يُبنى بوضع `write_only`.
- **سكربتات الأداء:** داخل حاوية `api`:
  ```bash
  python scripts/seed_perf.py --students 50000 --invoices 5000   # مدرسة PERF (بيانات اصطناعية)
  python scripts/bench_api.py --base-url http://127.0.0.1:8000 --school-code PERF --rounds 5
  ```
  من الجهاز يمكن تمرير `--base-url http://127.0.0.1:8001` و`python backend/scripts/bench_api.py`.

## الواجهة (الموجة 3)

- **تغيير كلمة المرور الإلزامي:** إذا كان `must_change_password` مفعّلًا على الحساب فكل المسارات تقود إلى `/change-password` حتى إتمام التغيير (`src/auth/guards.tsx`). رابط «تغيير كلمة المرور» متاح لكل المستخدمين في الشريط العلوي، وبعد التغيير تُستبدل الرموز وتُحدَّث بيانات الحساب.
- **تحديث الرموز (Single-flight):** الرموز محفوظة في كوكيز HttpOnly يديرها الخادم. عند تعدد الطلبات التي ترجع 401 يُنفَّذ طلب تحديث واحد فقط لـ `/auth/refresh` (بكوكي التحديث وترويسة CSRF) وتنتظر بقية الطلبات نتيجته، ثم تُعاد المحاولة. إذا فشل التحديث تُمسح مؤشرات الجلسة ويُغلَق الحساب في الواجهة (حدث `school-erp:auth-expired`).
- **تنزيل موحّد:** `apiDownload(path, fallbackName)` في `src/api/client.ts` يستخدم نفس مسار المصادقة/التحديث، ويقرأ اسم الملف من `Content-Disposition`، ويعرض رسالة الخطأ من الخادم عند الفشل (التقارير، PDF الفواتير، المرفقات، نموذج الاستيراد). الرفع الجماعي (الاستيراد/المرفقات) يمر أيضًا عبر `apiFetch` مع `FormData` دون فرض `Content-Type: application/json`.
- **الإشعارات للجميع:** رابط «الإشعارات» ظاهر في القائمة لكل مستخدم مصادَق (قراءة إشعاراته وتعليمها كمقروءة)، وقسم الإرسال يظهر فقط لمن يملك `notifications.manage`.
- **ترويسات الأمان وCSP:** كل استجابات `/api/*` تحمل `X-Content-Type-Options: nosniff`، `X-Frame-Options: DENY`، `Referrer-Policy: strict-origin-when-cross-origin`، `Permissions-Policy` و`Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`. بناء الواجهة (`npm run build`) يحقن وسم CSP في `index.html` (`default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'`)، وخادم التطوير/المعاينة يرسل ترويسات `nosniff`/`X-Frame-Options`/`Referrer-Policy`.
- **إمكانية الوصول:** رابط «تخطَّ إلى المحتوى»، `aria-label` و`aria-expanded` لقائمة التنقل، `role="alert"`/`role="status"` لرسائل الخطأ والنجاح، مؤشر تركيز واضح، واحترام `prefers-reduced-motion`.
- **الجودة:** 
  - `npm run lint` (ESLint 9 + typescript-eslint + react-hooks)، `npm run format:check` (Prettier)، `npm run test` (Vitest + React Testing Library + jsdom)، `npm run build`.
  - تغطي الاختبارات (26 اختبارًا في 9 ملفات): التحديث أحادي التنفيذ، انتهاء الجلسة، رفع `FormData`، أخطاء الـ API، التنزيل من `Content-Disposition`، الترقيم، بوابة تغيير كلمة المرور، ظهور الإشعارات لكل المستخدمين، معاينة الطباعة، تسجيل الدخول، صفحة الطلاب وصلاحياتها، وصفحة المحاسبة والمصروفات.
  - قياس التغطية: `npm run test:coverage` (Vitest v8).
  - الخادم: `pytest` مع `pytest-cov` (`--cov=app`)، التغطية الحالية نحو 86%، و`ruff check app tests` نظيف. اختبارات `tests/test_portal_reports.py` تغطي endpoints البوابة (الأبناء، الدرجات، الحضور، الفواتير، دفع mock) وتصدير التقارير Excel/PDF وبطاقة التقرير.

## الأمان والتشغيل

- **فحص الإعدادات عند الإقلاع:** في `ENVIRONMENT=production` يرفض الخادم الإقلاع إذا كان `JWT_SECRET` هو الافتراضي أو أقصر من 32 حرفًا، أو `CORS_ORIGINS` يحتوي `*`، أو `PAYMENT_PROVIDER` يساوي `mock`/فارغًا، أو `PAYMENT_WEBHOOK_SECRET` فارغًا. كذلك ويب هوك المدفوعات يرفض أي طلب إذا كان السر فارغًا في الإنتاج.
- **المرفقات:** الحد الأقصى للحجم `UPLOAD_MAX_BYTES` (افتراضي 10MB)، والامتدادات المسموحة `UPLOAD_ALLOWED_EXTENSIONS` (افتراضي: pdf, png, jpg/jpeg, gif, webp, doc(x), xls(x), csv, txt). الملفات الأكبر تُرفض بـ 413 وغير المسموحة بـ 415 مع حذف أي ملف جزئي. نوع MIME يُشتق من الامتداد، والتنزيل يتم بـ `Content-Disposition: attachment`.
- **المصادقة:** راجع قسم «المصادقة والصلاحيات» أعلاه (إبطال الرموز، منع إعادة الاستخدام، تغيير كلمة المرور الإلزامي، حد محاولات الدخول).
- **مفاتيح البيئة الجديدة:** `TRUSTED_PROXIES`، `UPLOAD_MAX_BYTES`، `UPLOAD_ALLOWED_EXTENSIONS`، `PAYMENT_CURRENCY`، `IMPORT_MAX_BYTES`، `IMPORT_MAX_ROWS`، `REPORT_MAX_RANGE_DAYS`، `EXPORT_MAX_ROWS`، `COOKIE_AUTH_ENABLED` (افتراضي `true`) (موضحة في `.env.example`). ومتغيرات سكربت النسخ: `BACKUP_PASSPHRASE`، `BACKUP_MODE`، `BACKUP_DIR`، `BACKUP_KEEP_DAYS`، `BACKUP_INCLUDE_UPLOADS`، `UPLOADS_DIR`.

## اختبارات التكامل (PostgreSQL)

- اختبارات التكامل (مثل `tests/test_fees_postgres.py`) تُخطى تلقائيًا إذا لم تكن PostgreSQL متاحة.
- متغيرات البيئة: `ITEST_ADMIN_URL=postgresql+psycopg://school_erp:school_erp@db:5432/postgres`، `ITEST_APP_URL=school_erp_itest`، `ITEST_DB_NAME=school_erp_itest` (الافتراضيات في `tests/conftest.py`).
- `tests/test_fees_postgres.py` يشمل اختبارات تزامن حقيقية على PostgreSQL: دفع متزامن على نفس الفاتورة (بلا دفع زائد)، إلغاء متزامن (مرة واحدة)، ويب هوك مكرر (تطبيق واحد)، ترقيم فواتير فريد، bootstrap متزامن (مدرسة واحدة)، واعتماد مسير رواتب متزامن (قيد واحد). تعمل تلقائيًا في CI (خدمة `postgres`).
- اختبارات الـ SQLite السريعة تعطّل `rate_limit` عبر dependency override، لكن عدّاد فشل الدخول يُختبر فعليًا (مع Redis إن توفر).

### ملاحظات الدرجات

- الدرجة المرجّحة = مجموع (درجة الطالب × وزن فئته) ÷ مجموع أوزان الفئات التي تحمل درجات للطالب في هذه المادة، ثم تُقرّب إلى رقمين. الفئات الفارغة لا تدخل المقام، فيبقى الطالب بنتيجة مفتوحة وليس متوسطًا مقلوبًا.
- الحفظ الجماعي للدرجات يُدرج الجديد ويحدّث الموجود؛ الدرجة الأعلى من الدرجة العظمى تُرفض بـ 422.
- إعادة الحساب تعيد بناء `term_results` بعد رصد درجات أو تغيير فئات/أوزان. عدد النتائج المفتوحة (بلا درجات كاملة) يُرجع في رد الإعادة.
- حذف تقييم يحذف درجاته أيضًا (لا نسخة سحابية)، والحذف يُسجّل في `audit_logs`.
- `teacher` يقرأ الدرجات (`grades.view`) فقط؛ إدارة التقييمات والدرجات تحتاج `grades.manage`.
- الـUI في `/grades` يدير الفئات والتقييمات والرصد وتوزيع التقديرات وإعادة الحساب.

### ملاحظات الرسوم والمحاسبة

- بنود الرسوم (`fee_items`) تربط بسنة دراسية وصف أو قسم اختياريًا. خطة الرسوم (`fee_plans`) تجمع بنودًا لصف أو قسم.
- حذف بند رسوم يعطّله (`is_active = false`) ولا يحذفه، حتى تبقى سطور الفواتير السابقة صالحة، ولا يظهر في القوائم.
- الفاتورة (`invoices`) لطالب مسجّل في سنة وفصل، بسطور وبنود رسوم. مجموع الأقساط (إن وُجدت) يجب أن يساوي الإجمالي، وإلا يُرفض الطلب بـ 422.
- الدفع (`POST /invoices/{id}/pay`) يحدّث الأقساط بالترتيب ويُنشئ قيدًا محاسبيًا متوازنًا: مدين صندوق/بنك، دائن ذمة العملاء. الدفع على فاتورة ملغاة يُرفض بـ 409.
- تزامن آمن: الدفع/الإلغاء/تأكيد الدفع الإلكتروني/اعتماد الرواتب تقفل صفوف الفاتورة والأقساط/المسير بـ `SELECT … FOR UPDATE` (PostgreSQL) قبل أي تعديل. ترقيم الفواتير والقيود (`INV-{year}-{term}-NNNN` و`JRN-NNNNNN`) يُولَّد داخل قفل `pg_advisory_xact_lock` لكل مدرسة فلا تتكرر الأرقام تحت التزامن.
- تكامل الفاتورة: يجب أن يتبع الفصل السنة الدراسية، وأن يكون بند الرسوم تابعًا لنفس السنة، وأن تنطبق قيوده (الصف/القسم) على تسجيل الطالب، وإلا 422.
- الفواتير الجماعية: `POST /api/v1/invoices/bulk-from-plan?academic_year_id=&term_id=&fee_plan_id=[&section_id=][&due_date=]` تحترم نطاق الخطة (قسم الخطة أو صفها؛ وطلب قسم مخالف يُرفض 422)، وتتحقق من أهلية كل بند لكل طالب بنفس قواعد الفاتورة الفردية (الأخطاء تُسجَّل لكل طالب في `errors`)، وتتخطى من لديه فاتورة سابقة في الفصل (`skipped`)، و`due_date` يجب ألا يسبق تاريخ اليوم.
- كل قيد محاسبي (`journal_entries`/`journal_lines`) يجب أن يكون متوازنًا (مجموع المدين = مجموع الدائن) ولا يحتوي صفًا موجبًا في عمودين؛ وإلا يُرفض بـ 422.
- الصلاحيات: `admin` و`registrar` لإدارة الرسوم، و`accountant` للقيود المحاسبية وعرض الرسوم. المعلم يرى الرسوم فقط.
- الـUI في `/fees` يدير بنود الرسوم والفواتير والدفع والقيود المحاسبية (مع ترقيم صفحات للفواتير والقيود).
- الفواتير الجماعية تُنشأ على دفعات من 500 طالب مع حجز أرقام متتالية تحت قفل الترقيم، وتعيد `created` و`skipped` و`errors`.
- الإلغاء (`POST /invoices/{id}/void` مع سبب) لا يحذف الفاتورة ولا قيودها؛ يضيف قيدًا معاكسًا متوازنًا لكل قيد دفع (بـ `reversal_of_id`)، يصفّر الأقساط، ويضع الفاتورة `voided`. الإلغاء يتطلب `accounting.manage`، والإلغاء الثاني يُرفض بـ 409. ترحيل `0008_invoice_void` يضيف أعمدة الإلغاء ويربط قيود الدفع القديمة بفواتيرها.


### ملاحظات المحاسبة والمصروفات

- المصروف (`POST /api/v1/expenses`) ينشئ قيدًا محاسبيًا متوازنًا: مدين `5100` «مصروفات تشغيلية» / دائن `1000` «صندوق البنك»، ويُربط القيد بالمصروف عبر `journal_entry_id`.
- ميزان المراجعة (`GET /api/v1/accounting/trial-balance`) يقبل `from_date`/`to_date` ويعيد أرصدة الحسابات ومجموع المدين والدائن.
- دفتر الأستاذ (`GET /api/v1/accounting/ledger?account_code=`) يعيد حركات حساب مرتبة بالتاريخ مع رصيد تراكمي.
- الصلاحيات: العرض يحتاج `accounting.view`، وتسجيل المصروفات يحتاج `accounting.manage`.
- الـUI في `/accounting` تدير تسجيل المصروفات وعرضها (مع ترقيم) وميزان المراجعة ودفتر الأستاذ.

### ملاحظات الرواتب

- صافي راتب الموظف = الأساسي + المكافآت − الخصومات. تُدخل المكافآت في `payroll_items.bonuses` من صفحة `/hr` أو `PATCH /api/v1/hr/payroll-runs/{id}/items/{item_id}`.
- عند إنشاء مسير رواتب (`apply_attendance=true` افتراضيًا) يُخصم عن كل يوم غياب (`absent`) في أيام عمل شهر المسير: الأساسي ÷ 30.
- اعتماد المسير ينشئ قيدًا محاسبيًا متوازنًا (مصروف رواتب / مستحق رواتب)، والاعتماد المتزامن يُنفَّذ مرة واحدة.

### ملاحظات الحضور

- `period_no = 0` يعني الحضور اليومي، وأي رقم أكبر يعني حصة محددة.
- الحفظ الجماعي upsert: يحدّث السجل الموجود ولا يكرره.
- يُرفض التاريخ المستقبلي والطالب غير المسجل في القسم بـ 422.
## ميزات متابعة (مرحلة 9)

- **نسخ احتياطي/استعادة DB:** `school-erp/scripts/backup_db.sh backup|restore` (pg_dump/gzip). متغيرات PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE.
- **استيراد جماعي للطلاب:** `POST /api/v1/students/import` (CSV أو XLSX؛ `.xls` القديم يُرفض بـ 415) + زر الاستيراد في صفحة الطلاب. يُقرأ الملف على دفعات 500 صف، والحدود: `IMPORT_MAX_BYTES` (افتراضي 5MB → 413) و`IMPORT_MAX_ROWS` (افتراضي 5000 → 422 مع تراجع كامل عن الاستيراد). يُسجَّل كل استيراد ناجح في `audit_logs` بإجراء `import` وكيان `student`.
- **سجل التدقيق (Audit Log):** `GET /api/v1/audit-logs` + صفحة `/audit`.
- **المرفقات:** `POST/GET/DELETE /api/v1/attachments` (تخزين محلي في `UPLOAD_DIR`).
- **البريد (SMTP):** إعدادات SMTP_* في `.env`؛ `send_email=true` في إرسال إشعار (BackgroundTasks).
- **تصدير PDF:** زر «طباعة / PDF» في صفحة التقارير (طباعة المتصفح).
- **CI/CD:** `.github/workflows/ci.yml` (pytest مع تغطية 80% + اختبارات PostgreSQL + lint/format/test/build للواجهة).
- **مدفوعات إلكترونية (بوابة):** `POST /api/v1/portal/invoices/{id}/pay-online` (مزود `mock` للتطوير فقط؛ في الإنتاج يرجع 503 والواجهة تخفي زر الدفع حتى يتم دمج مزود حقيقي) + `POST /api/v1/payments/webhook` (يقبل فقط حدث نجاح واضحًا ويطابق المبلغ والعملة والمزود مع الدفع).
- **طابور خلفي (RQ + Redis):** خدمة `worker` في docker-compose; إشعارات البريد تُضاف إلى الطابور عند توفر Redis.
- **فهارس أداء:** ترحيل `0010_performance_indexes`.
