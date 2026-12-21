# OpenQuest motion — 11 December 2026

OpenQuest now uses a moving mint navigation marker, quick page and research-tab transitions, stronger form focus and selected-option states, and brief feedback when activity or delivery status changes. The sidebar marker becomes an underline on mobile. Primary actions have an intent-triggered sheen; native disclosures retain their normal keyboard behavior. The existing forest/mineral dark theme and research hierarchy remain.

The shared implementation is `web/motion.css` and `web/motion.js`, loaded by the workspace, evidence helper and legacy extension. Two presentation events in `workspace.js` identify completed renders and loaded history rows. There is no added animation dependency. The motion module makes no API requests or storage changes. Content stays visible without Web Animations support.

Reduced motion applies at initial load and when changed during playback: spatial animation is cancelled, while active selection, focus and status text remain visible. Loading/activity loops pause offscreen and when the document is hidden. Routine live updates do not replay page entrances. Existing draft, focus, selection and scroll handling stays in the workspace renderer.

## Verification

See [checks and screenshots](evidence/ui-motion-20261211T061633Z/README.md).

- **34 browser checks passed** in Chromium: marker timing/alignment, rapid navigation, keyboard rating/checkbox selection, Thai/English and detail changes, reload, draft preservation, synthetic pending/delivered/failed receipts, offscreen loading, research SSE, research tabs, new visible activity, mobile disclosure, reduced motion, helper handoff and legacy keyboard scrolling.
- Feedback and conversation fit 1440, 768, 390 and 320 px. Helper and legacy fit 1440 and 390 px. Fifteen final screenshots were saved; desktop/mobile workspace, feedback, conversation, flow, helper and legacy renders were opened and inspected, together with pending/failure and reduced-motion screens.
- **Nine axe scans reported zero violations.** Gradient backgrounds leave `color-contrast` incomplete; supplementary conservative computed-color checks passed all 871 text/value/placeholder samples, with a minimum measured ratio of 6.069:1. Disabled/hidden text is excluded. These checks are not a full accessibility certification.
- JavaScript syntax checks passed all nine files in `web/`. All three pages have unique static IDs and their local assets exist. The six changed web assets served at port 8788 match the files on disk.
- All nine SQLite table fingerprints and all seven investigation heads/revisions/hashes match the pre-edit baseline. Provider configuration remains `gpt-6.1-sol` / Responses. Feedback and helper receipt tables remain empty.
- All six task browser sessions are closed. The final session list is empty and the local server remains available; the cleanup report preserves the initial listing that still contained three names immediately after closure.

## Corrections and limits

Early runner attempts sampled a focus transition before it settled, used an invalid unquoted numeric CSS attribute selector, checked a hash route before its event completed, and looked for the workspace status ID on the legacy page. The runner was corrected; failed reports are retained. The legacy advanced workflow strip also had a real mobile keyboard-access defect: its horizontally scrollable content had no focus target. It now has a labeled region, a tab stop and visible focus; an ArrowRight check verifies scrolling.

Feedback receipts and the inserted activity item are explicitly synthetic browser fixtures. The feedback API was intercepted and all other API writes were blocked; no Discord message, model call, research action or holdout use was performed. Existing paused research was only viewed. The previous webhook's failed delivery is not resolved by this UI work.

This is local presentation verification using Chromium viewport simulation, not physical-device/Safari testing, a performance benchmark or participant usability evidence. Rust/Python scientific code is unchanged, so the previously completed backend/scientific suites were not rerun. No public deployment or commit was made.
