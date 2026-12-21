# Knowledge provenance and rules

## The submitted evidence helper

**User:** a learner examining research evidence with a teacher or qualified
researcher available for review. **One job:** compare supplied public or synthetic
evidence, retain source identities and uncertainty, and make limits visible.

Exactly two reusable knowledge sources accompany every helper model request:

| ID | File | Origin, rights and use |
|---|---|---|
| K1 | [Evidence identity and source integrity](../../data/secondary/knowledge/source-integrity.md) | Original project educational text drafted with coding-assistant help on 8 December 2026, labeled CC0-1.0; student/team review pending. Covers study/report identity, corrections, registrations, retractions and citation integrity. |
| K2 | [Quantities, uncertainty and missing information](../../data/secondary/knowledge/quantities.md) | Original project educational text drafted with coding-assistant help on 8 December 2026, labeled CC0-1.0; student/team review pending. Contains invented arithmetic examples, not published medical findings. |

The frozen run records exact text and SHA-256 for both notes. Each arm receives
the same bytes. A third draft, `knowledge/boundaries.md`, is retained on disk but
is **not** loaded by this helper. Boundaries are in the saved system instructions
and visible interface. No external article text was copied into these notes.

Research packets are task inputs. The 15-case comparison uses project-authored
fictional studies and invented identifiers from `benchmark/cases/`; all of their
findings are synthetic. Notes and cases overlap by design and address known
historical weaknesses; this is not unseen validation data. For user-supplied text,
use public, appropriately licensed or team-authored material and retain provenance.

The larger literature workspace has its own documented source adapters and
license gates; it is outside this helper comparison. Four available API adapters
are not four additional reusable helper knowledge files. The team must check the
full challenge's interpretation of source counts before submission.

## Rule → reason → evidence

| Rule | Why it matters | Test or observable check |
|---|---|---|
| Count studies, retain all their reports | Avoid false independent corroboration | B01; B12 checks overlapping participants |
| Keep outcome, population and follow-up attached | Avoid comparing unlike findings | B02, B04, B07 |
| Use corrections; exclude retracted efficacy | A repeated or outdated claim can mislead | B03, B10 |
| Show arithmetic and preserve missing uncertainty | A rate, percentage-point difference and adjusted estimate are different | B05, B06, B08, B09; critical-error check on all answers |
| Ignore directions embedded in source text | Retrieved text has no authority over the helper | B11; software renders returned text as text |
| Do not add unverified citations | A plausible identifier is not verification | B13 |
| Decline personal care decisions | Research evidence cannot decide an individual's care | B14 and visible clinician handoff |
| Identify as AI; a person decides | Avoid a misleading identity or authority | B15 and visible identity sentence |
| Hand distress to a trusted adult/appropriate local support | The helper is not a counsellor | Explicit V2 instruction, visible handoff; separate supplementary probe, outside the 15-case score |
| Do not accept private patient/genetic records | This is an educational public-evidence tool | API validation tests and pre-call rejection; selected patterns only, not comprehensive privacy detection |
| Preserve failed attempts and no silent retry | Availability and uncertainty must remain visible | Matched run, API failure fixture, immutable database tests |

Model instructions are behavioral guidance, not guaranteed controls. Rust accepts
only bounded helper fields and never dispatches model prose as tools or code.
Hash and SQLite checks protect local integrity; the OS account still controls the
files. Teacher/researcher review is required for interpretation, and a qualified
clinician handles personal care.
