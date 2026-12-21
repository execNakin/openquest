---
name: OpenQuest
description: A field-study registry for inspectable research evidence.
colors:
  forest: "#13211b"
  mineral-canvas: "#0b100e"
  sheet: "#121a16"
  ink: "#e4eee8"
  muted: "#a2b5aa"
  line: "#283a30"
  failure: "#ff9a94"
  uncertainty: "#f0c979"
  action-mint: "#77d7a5"
typography:
  display:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans Thai", sans-serif'
    fontSize: "clamp(26px, 2.8vw, 38px)"
    fontWeight: 650
    lineHeight: 1.15
    letterSpacing: "-0.035em"
  headline:
    fontSize: "22px"
    fontWeight: 600
    lineHeight: 1.35
    letterSpacing: "-0.025em"
  body:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans Thai", sans-serif'
    fontSize: "14px"
    lineHeight: 1.55
  label:
    fontSize: "12px"
    fontWeight: 550
  mono:
    fontFamily: "ui-monospace, monospace"
    fontSize: "11px"
rounded:
  tag: "4px"
  control: "6px"
  sheet: "12px"
spacing:
  control-gap: "16px"
  section-gap: "22px"
  sheet-padding: "28px"
  desktop-gutter: "42px"
  mobile-gutter: "17px"
components:
  button-primary:
    backgroundColor: "{colors.action-mint}"
    textColor: "#09140d"
    rounded: "{rounded.control}"
    padding: "11px 17px"
  sheet:
    backgroundColor: "{colors.sheet}"
    rounded: "{rounded.sheet}"
    padding: "{spacing.sheet-padding}"
---

# Design System: OpenQuest

## Overview

The visual direction is a **dark field-study registry**: deep green-black navigation and canvas, mineral-text panels for plans, computed data and source records, and mint reserved for primary actions and active states. The OpenQuest mark pairs an open evidence book with a route ending at a clear destination. The dark palette is the default across the medical workspace, evidence helper, and legacy computational extension. Medical literature research is the default entry choice, general research remains selectable, and `/legacy.html` preserves the computational extension.

The interface prioritizes reading and operating a research record. Actual statuses, limits, source dates, failures and numerical uncertainty lead the visual hierarchy. Small labels carry supporting detail; larger headings identify the next decision.

## Colors

Forest anchors navigation and shell surfaces. The near-black mineral canvas separates the workspace from raised dark sheets. Pale mineral ink carries content; muted green-grey carries metadata; thin green-grey lines separate rows and panels. Mint is reserved for primary actions, focus, and selected workflow states.

Failure red and uncertainty amber are semantic signals. Text labels explain every status so color alone never determines meaning. Synthetic data and saved examples keep explicit text labels near results.

## Typography

The system uses the local system sans-serif stack, including Thai fallback, with no remote font download. Display headings use compact spacing and moderate weight. Body copy stays within roughly 75 characters per line. Tables use tabular numbers for comparison. Hashes and exact provider queries use monospace and wrap within their containers.

Use the documented display/headline/body/label roles. Dense supporting labels may be smaller than body text; primary decisions, titles and source abstracts retain readable hierarchy. Literature record headings are larger than bylines and identifiers.

## Layout

Desktop navigation is fixed at 232 px. The topbar is 68 px tall; main content uses the desktop gutter token and a 1580 px maximum width. The investigation opens in Conversation, with a flexible transcript/composer column and a 296 px research-flow disclosure at widths of 1150 px and above. Artifact tabs stay in the primary column. Literature concept/query grids use two equal columns.

At 1190 px the sidebar and gutters reduce. Below 1150 px the research flow moves above the conversation and defaults to collapsed; its expanded steps use four columns on tablets and a vertical path at 600 px and below. At 900 px navigation becomes a narrow icon rail, sidebar introduction/status footer are hidden, and setup stacks. At 750 px literature grids stack. At 600 px navigation becomes a sticky 63 px top row, main gutters reduce, and results stack. Evidence sheets may shrink below their content's intrinsic width, and their heading/tag groups wrap. Artifact tabs and transcript scrolling stay within their own regions; the page itself should fit the viewport.

The mobile research workspace reserves 79 px of document scroll padding and control scroll margin so navigation cannot cover research actions when they scroll into view.

## Elevation & Depth

Tonal gradients distinguish the canvas, navigation shell and reading sheets; a restrained environmental wash adds depth without competing with content. Sheets use fine borders rather than stacked shadows. Focus and active workflow markers use localized outlines/rings. Avoid elevating decorative containers above evidence or introducing shadow-heavy floating panels into ordinary reading flows.

## Shapes

Sheets use gently rounded corners, controls use smaller corners, and tags are compact rectangles. Stage markers and status dots are circles; the synthetic notice uses a small diamond. Borders remain thin and muted. Do not transform numerical tables into decorative cards that hide comparison columns.

## Components

- **Buttons:** mint primary action with dark text, outlined secondary action, 44 px default minimum height. Hover briefly lifts enabled primary actions; visible keyboard focus uses a two-pixel outline. Disabled actions remain visibly unavailable.
- **Inputs:** sunken green-black fill, muted border, clear persistent label. Errors appear as text notices with recovery information. Do not use placeholders as the only label.
- **Navigation:** text and line icons on desktop; compact icons on mobile. Keep accessible names when labels visually collapse. The active destination has a filled tonal state, `aria-current` and a mint marker: vertical on the sidebar, horizontal under the selected mobile link. The marker follows a change of destination and settles immediately after resizing or changing presentation preferences.
- **Status tags:** green for passed, red for failed, amber for uncertain, neutral for metadata; text is mandatory. A configured model is not a completed call.
- **Research flow:** eight linked steps in medical mode and seven in general mode: plan, search/read with provider branches, evidence, alternatives, medical review when applicable, proposal, report and completion checks. Labels distinguish saved, partial, queued, running, paused and failed work. Each step opens its artifact tab; a saved step denotes a workflow check, not scientific validity.
- **Legacy agent progress:** `/legacy.html` retains its scientific workflow strip, planner work plan, expandable worker sessions and separate question/direction controls. These describe the preserved computational extension rather than the literature investigation.
- **Conversation:** the investigation landing tab interleaves timestamped public action summaries, actual tool observations and user/helper turns. The labeled composer sends a question to the existing evidence reader using bounded saved excerpts, revision/time, source/evidence IDs, available proposal/review/report and up to two prior answers. Answers link to their saved record and exact input. Loading saved records and pending requests block another submission; failed, rejected and unconfirmed requests remain visible without automatic resubmission. Start, stop and scientific editors are separate controls. Conversation metadata and drafts persist in localStorage; saved answers load from the API. Editor drafts remain in memory.
- **Evidence tables and charts:** aligned numbers, source-aware captions, keyboard-operable gene selection, sortable/filterable table, and separate discovery/holdout evidence. The gene table renders up to 40 matches and explains filtering for the rest.
- **Literature records:** source title, record type, identifiers and date precede expandable source text/provenance. Trial registrations remain visibly distinct from articles. Show incomplete source coverage next to the record list.
- **General research:** topic and editable plan lead to sources, evidence, ideas/proposals, report and action history. Sources retain original wording and access labels. Exact quotations, interpreted relations, speculative ideas and proposed experiments use distinct sections. Editors preserve drafts and focus through presentation changes; exclusions require a reason and remain in history.
- **Medical research:** add a readable appraisal/decision tab with study type, population, comparator, outcomes, limits, all hypothesis comparisons, NEMESIS challenges and next validation. Show whether the review matches current evidence. Use the established flat sheets and separators; keep study text readable on narrow screens. Draft edits survive language, detail and tab changes. Proposals stay unavailable until their selected hypothesis has a current review.
- **Live investigation progress:** committed revisions update the transcript and flow through SSE, with verified history/detail polling on disconnection. Planner/Worker status, roles and consumed resources live inside the flow disclosure. Keep recorded roles visible after completion. Preserve drafts, selection, focus, expanded details and scroll during updates; defer rerendering during IME composition. Follow new transcript items when already near the bottom and let readers expand earlier events. Public summaries describe actions and observations; roles use the same configured model and never expose private reasoning.
- **Motion:** the mint destination marker provides continuity through navigation in 300 ms. Page changes use a 220 ms entrance; artifact tabs, newly visible activity and status changes use 180 ms. Brief control color transitions, selected feedback options, form focus borders, a single primary-action sheen and the existing logo-route draw acknowledge deliberate interaction. Use native CSS and Web Animations with decelerating easing; keep content visible without animation support. Do not replay entrances on an unchanged research update or animate restored disclosures. Preserve drafts, selection, focus and scroll. Pause loading/activity loops offscreen and when the document is hidden. Honor `prefers-reduced-motion`, including changes during playback: cancel spatial effects, retain immediate active/focus/status styling and keep pending status text visible beside a static indicator.

## Do's and Don'ts

- Do preserve the forest/mineral surface roles and the existing scientific hierarchy in the dark palette.
- Do label synthetic output, saved examples, model calls and failed sources truthfully.
- Do keep long titles, queries and hashes readable on mobile, with table scrolling confined to its region.
- Do preserve focus, labels, contrast and reduced-motion behavior when adding screens.
- Don't imply a complete search, verified human identity or clinical validity through visual status.
- Don't introduce remote imagery or fonts as a dependency of the local workbench.
