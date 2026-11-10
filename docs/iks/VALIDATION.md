# Local validation

All commands ran on Malvin's Fedora computer, on `feature/real-iks-bilingual-menus`.
`main` remains at `ef76649`. Nothing was pushed or deployed.

- Django system check: no issues (0 silenced).
- `makemigrations --check --dry-run --settings=config.test_local`: No changes detected.
- Focused new menu tests: 17 tests, OK (also included in the regression/full runs).
- IKS + registration + phone-protection regression set: **85 tests, OK**, 12.739 seconds.
- Full backend suite: **223 tests**, 16.430 seconds, **25 failures and 3 errors** (195 passed).
- Comparable untouched-main snapshot: **206 tests**, 15.823 seconds, **25 failures and 3 errors**. After accounting for the renamed support-count test, there are no newly failing test names. Remaining failures concern the existing fixed sensor/demo profile versus older rate/window/headroom expectations. Those sensor rules were deliberately not changed in this task.
- Frontend TypeScript/Vite build: passed; 2,576 modules transformed. Existing plugin-deprecation and large-chunk warnings remain.
- Frontend lint: **4 existing errors**, 0 warnings: unused `err` in AlertsPage.tsx; one `any` in services/api.ts; two `any` declarations in types/index.ts. These same declarations are present in main; they were not introduced by this feature.
- `git diff --check`: passed.

Logs are in `/home/seh/muzaguard-menu-tests.log`, `/home/seh/muzaguard-feature-regression-tests-final.log`, `/home/seh/muzaguard-backend-tests-final.log`, `/home/seh/muzaguard-baseline-tests.log`, `/home/seh/muzaguard-frontend-build-final.log` and `/home/seh/muzaguard-frontend-lint-final.log`.

Fresh schema/data migrations succeeded as part of creating the disposable local PostGIS test databases, which Django then destroyed. The normal configured database is non-loopback, so no `migrate` or seed command was run against it. The initial `makemigrations` invocation used normal settings before isolation; Django may have made its routine read-only migration-history check against that configured database. Subsequent checks and all tests used explicit local-only settings. No production database writes, live manual reports, push or Render deployment were performed.

A local baseline source snapshot was created at `/home/seh/muzaguard-baseline-check` to distinguish pre-existing failures without checking out or changing main. Implementation inputs remain under `/home/seh/muzaguard-feature-inputs`. These are not committed to the project.
