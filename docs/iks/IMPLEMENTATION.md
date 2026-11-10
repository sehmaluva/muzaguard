# Grouped IKS reporting — local feature branch

## What changed
- 20 literature-backed indicators in five groups. `backend/apps/iks/catalogue.json` is the editable source of labels, short menu titles, all bilingual menu text, citations and provenance. No weights or calibrated lead times are assigned.
- `category` is the database group code (`birds`, `insects`, `plants`, `sky`, `river`). API indicators also expose `group_en` and `group_sn`. Legacy categories remain available for historical records.
- ChiShona labels are draft translations (`translation_draft=true`); review every label with a local knowledge holder, especially tamarind and bamboo. Mashuramurove and hwakwa are documented names, not validation of the full translated sentences.
- Source fidelity corrections to the original menu draft: I2 says **butterflies present**, not a measured abundance. S4 says **wind blowing towards the west**, not wind from the west. The supplied workbook explains both distinctions. These signs do not prove predictive accuracy or local adoption of comparative Malawi/South Africa evidence.
- USSD uses the saved `AlertRecipient.preferred_language`; an unknown number defaults to ChiShona. No language-choice opening screen. Main menu 1 report / 2 current risk / 3 help / 4 switch language / 0 exit. Group → sign → confidence → confirmation. `1*1*1*5` displays confirmation; `1*1*1*5*1` saves. `0` goes back. Every screen including `CON `/`END ` is at most 160 characters.
- WhatsApp uses Meta reply buttons and interactive lists. Unknown number: English/ChiShona buttons, then save the preference. Existing number: main menu. `menu`/`menyu` resets; `english`/`shona`/`chishona` switches at the current step. Unknown text returns the main menu, not an unclassified report. Existing image/audio intake remains for coordinator review; free text/code matching remains for SMS and captions.
- Language preferences alone do **not** register a person for alert broadcasts: new records are inactive, registration-in-progress, without consent. Existing registrations keep their channel, consent and active status. SMS/web registration remains available; the old USSD/WhatsApp text-registration entry flow is replaced by these reporting menus.
- Both report paths retain encrypted phone + keyed phone hash, channel (`source`), language, indicator, group snapshot, confidence and server timestamp. GPS remains supporting and optional at intake; no new GPS dependency.
- Persistent `MenuConversation` and `MenuReceipt` records serialize conversation updates and suppress provider retries. USSD uses Africa's Talking `sessionId` for safe session isolation; the web tester without an id must begin with empty text before a new session.
- Current flood-risk menu uses a real Chadereka station assessment from the last 15 minutes. It does not run a forecast, send SMS, or show a simulated station's risk.

## Existing reports and migrations
- Schema migration 0010 adds source/draft metadata, report language/group and menu state/receipts.
- Frozen data migration 0011 seeds all 20 signs and deactivates the six known dummy codes. Old rows and protected report/matched-indicator links remain intact. Historical observations are **not** relabelled or guessed into new indicators. Their old category is copied into the group snapshot; old report language stays blank because it is not known.
- Retired indicators no longer appear in menus or qualify for new corroboration. The old migration 0002 now contains its original frozen six-item seed rather than importing the evolving runtime registry; this is necessary for fresh database installs before the new fields exist.
- The existing repo had retired automatic corroboration. This branch restores the explicitly requested rule: two or more distinct phones, confidence >=3, within 12 hours, in the station ward, plus positive sensor rate, raise one band (high is capped). No sensor band or flat/falling water means no increase. Sensor rate computation and coordinator SMS approval/delivery code are unchanged.

## Running locally / later deployment
The configured normal development database was non-loopback, so **no normal dev or Render database was migrated**. No push/deployment was performed.

Once a genuinely local database is selected and backed up:

```sh
cd backend
.venv/bin/python manage.py migrate
```

On Render, after reviewing/merging/deploying this branch, run `python manage.py migrate` through the normal release process. This seeds the catalogue automatically. Do not use the test settings on Render. No `makemigrations` is needed there.

After deliberate future edits to the editable catalogue, refresh labels with:

```sh
python manage.py seed_sample_iks
```

Despite its historical name this command now refreshes indicators only; it never invents reports. Archived old demo reports are retained for audit, not used in new corroboration.

## Offline test target
```sh
cd backend
.venv/bin/python manage.py test apps.iks.test_menus --settings=config.test_local --noinput
.venv/bin/python manage.py test --settings=config.test_local --noinput
cd ../frontend
npm run build
npm run lint
```
`config.test_local` explicitly selects a disposable PostGIS database named `test_muzaguard_iks_menus` on the local PostgreSQL Unix socket, with the current OS user. It overrides outbound credentials and uses fast test-only password hashing. PostgreSQL/PostGIS and a local role able to create test databases are prerequisites. It never uses DATABASE_URL for test connections. Do not use `--keepdb` after migration/transaction tests if you need initial seed rows restored; use a fresh test database.

## Manual acceptance check
- Review draft ChiShona with knowledge holders and confirm which comparative signs Chadereka uses.
- Exercise the deployed Meta interactive lists/buttons and Africa's Talking callback/sessionId on real test phones after deployment approval; no provider calls were made for manual/live testing here.
- Confirm a known phone starts in its saved language on both channels; an unknown USSD caller starts in ChiShona; an unknown WhatsApp sender sees the two language buttons.
- Submit one report per channel, cancel/change another, retry a webhook and verify no duplicate. No actual test reports were submitted to production.
