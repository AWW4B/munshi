# Roadmap and risks (Phase 0.6)

## Order (from the master prompt, adjusted to what the audit found)
1. **Phase 0 leftovers.** Finish the layout sweep: dialogs/sheets, phone 375×812 and 360×640, 1366×768, 1440×900 (AWW-27).
2. **Phase 1 — integrity and security:**
   - written permission matrix enforced in the backend (cashier must not read owner reports, 6.2/6.3/14.1/A22);
   - console privacy: redacted by default, admin-only audited reveal (AWW-16);
   - Core DB holds conversation memory → move to the Shop PC or Logs (4.1);
   - idempotency on every write; restore from backup (14.4);
   - offline write queue (15.2);
   - the dead/unclear items: AWW-17, 19, 20, 23, 24, 25, 26.
3. **POS core** — the size depends on decision 1 below (AWW-29).
4. **Phase 2 — transport:** real two-process pairing tests, forced-NAT relay test, the mobile states (AWW-18), measure and fix the 3.2 MB / 5-minute report.
5. **Phase 3 — agent:** live end-to-end with the real model (ledger), "which Ali?", open-report-by-name, intent/result cache, voice latency measured per stage.
6. **Phase 4 — Developer Console:** one console with Overview, Requests (redacted), Access approvals, Health. Fold or remove static/dev (AWW-22).
7. **Phase 5 — desktop consolidation, schema page, setup wizard, tutorials.** The Settings/Data split is already done; it still needs the owner's click-through.
8. **Phase 6 — OCR** with real handwritten samples (AWW-28); import through validated services with duplicate prevention.
9. **Phase 6B — local analytics** (A25).
10. **Phase 7 — design pass and colour scheme.**

## Risks
- **POS scope.** A7–A12 plus A14.3 is effectively a second product, many weeks of work, and every piece needs the 3-case end-to-end tests that drive the real UI.
- **OCR accuracy.** No CPU-only engine reads handwritten Nastaliq reliably today; Tesseract scored 0/18 on Nastaliq print. Without the cloud option, handwritten khata will mostly be typed by hand in the review table.
- **Installer size.** Tesseract adds ~192 MB, which matters for shopkeepers on mobile data.
- **Real-call budget.** 15 calls is tight for agent + STT/TTS + voice latency + OCR cloud + schema assist. Most acceptance checks will use the fake provider; only the final proof uses real calls.
- **Device testing.** There is no Android device or emulator in the loop yet (JDK problem), so mobile camera, MediaSource audio and the APK stay UNVERIFIED until one is available.
- **Minimum-spec benchmark.** No Core 2 Duo / 2 GB machine is available. A throttled VM or CPU-limited profile is the substitute, and its numbers are estimates.
