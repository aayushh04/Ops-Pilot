---
name: OpsPilot
description: Back-office copilot for a fictional demo broker, printed as a cheque and draft security leaf.
colors:
  ink: "#15191E"
  ink-soft: "#3D4852"
  muted: "#5B6670"
  faint: "#7A8590"
  zero-figure: "#9AA5AE"
  paper: "#F4F7F2"
  panel: "#FFFFFF"
  panel-2: "#EDF2EC"
  paper-secondary: "#E9EFE8"
  micr-paper: "#FBFCFA"
  line: "#D3DCD2"
  line-2: "#E4EAE3"
  table-line: "#DCE3DA"
  micr-perforation: "#B9C6B8"
  micr-divider: "#C8D3C7"
  micr-ink: "#2A3440"
  guilloche-deep: "#9DBBA6"
  guilloche-light: "#B9CFC0"
  navy: "#16325C"
  navy-2: "#1F3E6C"
  navy-well: "#13294C"
  navy-rule: "#2D4C7A"
  rail-text: "#E6EDF5"
  rail-muted: "#A9BAD0"
  rail-accent: "#9CC3F5"
  action: "#1D4E89"
  action-hover: "#173F70"
  selection: "#C9DCF2"
  critical: "#B42318"
  high: "#B54708"
  warning: "#8A6100"
  info: "#475467"
  ok: "#1F6E4A"
  chart-teal: "#0E7490"
  warn-bg: "#FBEDEB"
  warn-border: "#E7B4AE"
  warn-text: "#8C1D13"
typography:
  headline:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "1.75rem"
    fontWeight: 700
    lineHeight: 1.15
    letterSpacing: "-0.012em"
  title:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "1.06rem"
    fontWeight: 700
    letterSpacing: "-0.012em"
  body:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "tnum"
  body-instrument:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "0.98rem"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "0.72rem"
    fontWeight: 700
    letterSpacing: "0.07em"
  figure:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "1.55rem"
    fontWeight: 600
    lineHeight: 1.1
    fontFeature: "tnum"
  dateline:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "0.78rem"
    fontWeight: 400
    letterSpacing: "0.04em"
  micr:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "0.74rem"
    fontWeight: 400
    letterSpacing: "0.03em"
rounded:
  sharp: "3px"
  favicon: "4px"
  dot: "50%"
spacing:
  2xs: "0.25rem"
  xs: "0.5rem"
  sm: "0.75rem"
  md: "0.9rem"
  lg: "1.1rem"
  xl: "1.25rem"
  page-bottom: "3rem"
components:
  button-primary:
    backgroundColor: "{colors.action}"
    textColor: "{colors.panel}"
    rounded: "{rounded.sharp}"
  button-primary-hover:
    backgroundColor: "{colors.action-hover}"
    textColor: "{colors.panel}"
    rounded: "{rounded.sharp}"
  button-secondary:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sharp}"
  demo-banner:
    backgroundColor: "{colors.panel-2}"
    textColor: "{colors.ink-soft}"
    rounded: "{rounded.sharp}"
    padding: "0.42rem 0.75rem"
  amount-box:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.figure}"
    rounded: "{rounded.sharp}"
    padding: "1.05rem 0.95rem 0.8rem"
  instrument:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.body-instrument}"
    rounded: "{rounded.sharp}"
    padding: "1.1rem 1.15rem 0"
  micr-band:
    backgroundColor: "{colors.micr-paper}"
    textColor: "{colors.micr-ink}"
    typography: "{typography.micr}"
    padding: "0.6rem 1.15rem 0.65rem"
  ledger-row:
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    padding: "0.52rem 0"
  note:
    backgroundColor: "{colors.panel-2}"
    textColor: "{colors.ink-soft}"
    rounded: "{rounded.sharp}"
    padding: "0.65rem 0.8rem"
  warn:
    backgroundColor: "{colors.warn-bg}"
    textColor: "{colors.warn-text}"
    rounded: "{rounded.sharp}"
    padding: "0.65rem 0.8rem"
  sidebar-rail:
    backgroundColor: "{colors.navy}"
    textColor: "{colors.rail-text}"
  sidebar-nav-active:
    backgroundColor: "{colors.navy-2}"
    textColor: "{colors.panel}"
    rounded: "{rounded.sharp}"
  sim-clock:
    backgroundColor: "{colors.navy-well}"
    textColor: "{colors.panel}"
    rounded: "{rounded.sharp}"
    padding: "0.6rem 0.7rem"
---

# Design System: OpsPilot

## Overview

**Creative North Star: "Cheque & Draft Security Print"**

Every finding is a payable instrument. The app borrows the material language of an Indian bank cheque leaf: a security-ink navy rail, a faintly green cheque-paper ground, white leaves laid on it, a fine guilloché rule along the top edge of every box that carries an amount, figures and codes set in tabular monospace like a MICR line, and a crossing stamped across a draft once a human has approved it. The look is flat, ruled and printed, never lit or glossy. It replaces stock Streamlit and refuses both the dark trading-terminal dashboard and the pastel SaaS card grid.

Density is that of an operations ledger read on a 1280 to 1920 px laptop: ruled rows, small uppercase labels, compact padding, a 1480 px content ceiling. Hierarchy comes from weight, case and the 1.125-ish heading ladder, not from colour. Colour is reserved for two jobs only: the one ink-blue action colour on things you can press, and the four severity hues, which never appear without a glyph and a word.

The system lives inside Streamlit's theme (`.streamlit/config.toml`) plus one injected stylesheet with custom properties on `:root` (`app/components/ui.py`). Fonts are self-hosted variable files (Public Sans 100-900, JetBrains Mono 100-800) served from `app/static/fonts`. The favicon and sidebar mark are the same device: a navy square with two parallel crossing strokes.

**Key Characteristics:**
- Navy security-ink rail; cheque-paper ground; white leaves with 1 px green-grey rules.
- One action colour (ink blue) on pressable things only.
- Severity is glyph + uppercase word (+ mono count), never colour alone.
- Every figure, date, ID and code in tabular monospace; names and prose in the sans.
- Guilloché appears on amount boxes and instruments only.
- Sharp 3 px corners everywhere; flat colour, no gradients, glass or grain.
- Signature move: the MICR facts band and the A/C PAYEE crossing on approved drafts.

## Colors

A restrained print palette: green-tinted paper neutrals, one navy family for the shell, one ink blue for action, and four earthy severity inks.

### Primary
- **Ink Blue** (action): the only action colour. Primary buttons, links, active tab text, focus ring. Never used for decoration or headings.
- **Ink Blue Pressed** (action-hover): primary button hover fill.

### Secondary
- **Security-Ink Navy** (navy): the sidebar rail, the A/C PAYEE crossing lines and lettering, code text, favicon ground.
- **Navy Leaf** (navy-2): rail secondary surface, active navigation item.
- **Navy Well** (navy-well): the simulated-clock box recessed into the rail.
- **Navy Rule** (navy-rule): borders and separators inside the rail.
- **Rail Text / Rail Muted / Rail Accent** (rail-text, rail-muted, rail-accent): text on navy, rail section headers and clock label, and the mark outline plus rail primary colour.

### Tertiary (severity inks)
- **Critical Red** (critical): critical severity mark, bounced-debit ring, Streamlit red.
- **High Amber-Brown** (high): high severity mark.
- **Warning Ochre** (warning): warning severity mark; deliberately dark enough to pass contrast on white.
- **Info Slate** (info): info severity mark.
- **Settled Green** (ok): paid SIP debit dots, Streamlit green.
- **Chart Teal** (chart-teal): fifth categorical chart colour only. Chart order: action, ok, high, warning, chart-teal, muted.

### Neutral
- **Ink** (ink): body text, headings, figures.
- **Soft Ink** (ink-soft): banner and note text, crossed-draft body, dataframe header text.
- **Muted** (muted): subtitles, labels, facts-table keys, sub-lines.
- **Faint** (faint): "Note" row marker, MICR field captions.
- **Zero Figure** (zero-figure): an amount box whose value is zero greys out, so empty KPIs recede.
- **Cheque Paper** (paper): app background.
- **Panel** (panel): leaves: amount boxes, instruments, bordered containers, expanders.
- **Panel Tint** (panel-2) and **Paper Secondary** (paper-secondary): banner, note, dataframe header, code background; Streamlit secondary background.
- **Rule** (line) and **Hairline** (line-2): container borders, and ledger-row and facts-table separators. **Table Line** (table-line) for dataframe borders.
- **MICR Paper / Perforation / Divider / MICR Ink** (micr-paper, micr-perforation, micr-divider, micr-ink): the facts band's lighter strip, its dashed tear line, field separators and text.
- **Guilloché Deep / Light** (guilloche-deep, guilloche-light): the two interleaved sine strokes of the guilloché rule. The direction contract named a single tint (#CFE0D3); the build uses this two-stroke pair, and the build is normative.
- **Selection** (selection): text selection background.
- **Warn Bg / Border / Text**: the grounding-failure and caution notice.

### Named Rules
**The One Ink Rule.** Ink blue marks what can be pressed and nothing else. If an element is not a button, link, active tab or focus ring, it is not blue.

**The Glyph-and-Word Rule.** Severity is always a shape (filled diamond critical, filled circle high, half circle warning, hollow circle info) plus the uppercase word. Colour is the third signal, never the only one.

**The No-Violet Rule.** No violet, purple or indigo anywhere; the blues stay in the navy/ink family.

## Typography

**Display Font:** none (no separate display face)
**Body Font:** Public Sans (with system-ui, sans-serif)
**Label/Mono Font:** JetBrains Mono (with ui-monospace, monospace)

**Character:** a plain civic sans for every word, and a tabular mono for every number, date and code, the way a cheque prints prose in one face and the MICR line in another. `font-variant-numeric: tabular-nums` is set globally so even sans figures align.

### Hierarchy
- **Headline** (700, 1.75rem, 1.15): page title, one per page. Streamlit heading ladder: 1.75 / 1.375 / 1.125 / 1 / 0.9375 / 0.875rem at weights 700 / 650 / 600.
- **Title** (700, 1.06rem): desk section and review-pane titles, facts-table heading.
- **Body** (400, 15px base; ledger rows 0.92rem / 1.45): running text; page subtitles 0.9rem muted, max 72ch.
- **Instrument body** (400, 0.98rem, 1.6): the draft message on an instrument, max 70ch.
- **Label** (700, 0.72rem, 0.07em, uppercase): amount-box labels, metric labels, severity words (0.06em). Rail section headers and clock label use 0.66 to 0.7rem at 0.09em.
- **Figure** (mono 600, 1.55rem, 1.1): amount-box values; Streamlit metric 1.4 to 1.5rem. Units inside a figure drop to 0.95rem muted sans.
- **Dateline** (mono, 0.78rem, 0.04em, uppercase): the simulated date line under a page title, e.g. `MON 07 DEC 2026 · 08:00 IST`.
- **MICR** (mono, 0.74rem, 0.03em): the facts band; facts-table figures 0.82rem mono.

### Named Rules
**The Figures-in-Mono Rule.** Money (Indian grouping, ₹), dates, IDs, counts and codes are mono; names and prose are sans. Decide per value, not per column.

**The Weight-and-Case Rule.** Rank by weight and case, not by colour or size jumps. Headings are tightened (-0.012em); labels are opened up (0.06 to 0.09em) and uppercase.

## Layout

Wide Streamlit layout capped at 1480 px, 1.1rem top and 3rem bottom padding, header collapsed to 2.25rem. Desktop only (1280 to 1920 px); no mobile treatment is designed.

The first viewport is fixed in shape: navy rail at left (mark, role switcher, simulated clock, then navigation in Operations / Desks / Governance sections); at the top of the content, the demo banner, then page title with subtitle and dateline on the left and the action controls on the right; then one row of amount boxes in an equal-column grid (gap 0.75rem); then ruled content. The Daily Ops Brief lays desk sections in two columns, each a bordered container: the title on a 2.5rem line with the "Review" link at right on that same line, severity tags on their own line below, then ledger rows. Ledger rows are a two-column grid (118 px mark column, then text) with 0.9rem gap and 0.52rem vertical padding. The Approval Queue review pane splits 7:5, instrument left, facts table right. On the Decided tab, crossed instruments sit in one two-column grid (1rem gap, equal-height leaves, 1.25rem below) under a section heading (1.06rem / 700, 0.75rem below).

Spacing rhythm is small and rem-based: 0.25, 0.5, 0.75, 0.9, 1.1, 1.25rem.

## Elevation & Depth

Flat by default. Depth is tonal and ruled: white leaves on green-tinted paper, 1 px rules, a lighter MICR strip below a dashed perforation, a darker navy well inside the rail. There are no resting shadows on any surface.

### Shadow Vocabulary
- **Button lift** (`box-shadow: 0 2px 6px rgba(21,25,30,.12)`): only on a hovered, enabled button, removed on press.

### Named Rules
**The Flat Leaf Rule.** Surfaces never cast shadows at rest. The only shadow in the system is a button's hover lift.

## Shapes

Sharp, printed corners: 3 px radius on every box, control, button, banner, note and the clock (favicon 4 px). The only round things are the SIP debit dots (11 px, 50%) and the scrollbar thumb. Borders are 1 px solid rules; the MICR band's top edge is dashed like a tear line. The guilloché rule is an 8 px tall repeat-x SVG band (24 x 8 tile, two interleaved quadratic sine strokes at 0.9 stroke width) clipped to the top edge of amount boxes and instruments. The A/C PAYEE crossing is a 150 px band of two parallel 1.5 px navy lines rotated -30 deg across an instrument's top-left corner (top 20 px, left -36 px), transparent between them.

## Components

### Buttons
Tactile and quiet: one button pair, a filled ink-blue primary and an outlined white secondary.
- **Shape:** sharp corners (3 px).
- **Primary:** ink-blue fill, white text, weight 600. One per region: "Advance one day", "Approve and send".
- **Secondary:** white fill, 1 px rule, ink text: "Re-run today's job", "Save edit", "Reject", "Download CSV".
- **Hover / Focus:** step up 1 px with the button lift shadow; primary darkens to ink blue pressed. Press steps down 1 px and drops the shadow. All transitions 160 ms on `cubic-bezier(.16,1,.3,1)`. Focus is a 2 px ink-blue outline, 2 px offset.
- **Labels:** verb + object ("Approve all eligible", "Open Approval Queue"), with a leading Material Symbols icon where useful.

### Severity mark
Inline glyph (11 px SVG) + uppercase word, 0.72rem 700, 0.06em, in the severity ink, with an optional mono count in ink. Rows without severity show a faint uppercase "Note".

### Cards / Containers
- **Corner Style:** 3 px.
- **Background:** panel white on paper.
- **Shadow Strategy:** none (see Elevation).
- **Border:** 1 px rule.
- **Internal Padding:** Streamlit default for bordered containers; amount boxes 1.05 / 0.95 / 0.8rem.

### Amount box (KPI)
White leaf, guilloché rule on top, uppercase label, mono figure, muted sub-line (0.76rem). Zero values turn zero-figure grey. Streamlit `st.metric` is restyled to match.

### Inputs / Fields
Streamlit widgets with `showWidgetBorder`: 1 px rule, 3 px radius, paper-secondary fill, Material search icon on filter inputs. Focus uses the global ink-blue focus ring.

### Desk card
Bordered container on the Daily Ops Brief. The title (1.06rem / 700) sits on a 2.5rem line; the "Review" page link (Material arrow icon, 2.5rem minimum height, nudged 8 px down inside main-area columns) shares that line at right. Severity tags follow on their own line, then ledger rows.

### Navigation
The navy rail: mark (30 px outlined square with two white crossing strokes) + "OpsPilot" in white 1.18rem with a rail-muted subline; role selectbox; simulated clock in the navy well (uppercase label, mono white date). Navigation sections headed in rail-muted uppercase 0.7rem / 0.09em; each page carries a Material Symbols icon; the active page sits on navy leaf. Tabs: weight 600, the selected tab in ink blue.

### Demo banner
A quiet ruled strip on every page: panel tint fill, 1 px rule, 0.78rem soft-ink text, a 14 px outline shield glyph.

### Instrument (signature)
A draft printed as a cheque leaf, laid out as a flex column. Guilloché rule at top; a "Pay **Name**" line with uppercase meta (channel, desk, draft no.) in muted 0.78rem; the message in instrument body; and pinned to the foot (margin-top auto, so leaves of different lengths in a grid end on the same line) the **MICR band**.

**MICR band:** a full-bleed lighter strip below a dashed perforation, in mono, each field captioned in faint uppercase and separated by a 1 px divider rule on its left (0.7rem padding each side). It carries at most five items in a fixed order: IDs first (client, application, SIP ... IDs, at most two), then up to two money figures, then one count. Money is in Indian format (₹1,85,000), ISO dates read "07 Dec 2026"; the full facts stay in the facts table. The fields wrap; the row is shifted left by one separator width inside a clipping box, so the divider of whichever field starts a line is hidden and a wrapped line never begins with a rule.

**A/C PAYEE crossing:** once approved, the crossing (label "A/C Payee", 0.62rem / 700, 0.12em, uppercase, navy) is stamped on once (200 ms, scale 1.08 to 1 with fade, disabled under reduced motion). Crossed leaves reserve the corner: the payee line indents 6.75rem and the body drops 1.35rem and softens to soft ink; the meta line gains "approved by <name>".

### Facts table
Beside every draft: muted key column (42%), ink value column, hairline separators. Values are mono (0.82rem) only when they are figures, dates or IDs; names and prose stay in the sans. Money in Indian format, dates as "07 Dec 2026".

### Notices
**Note:** panel tint, rule border, soft ink. **Warn:** warn bg, warn border, warn text; used for failed grounding checks.

### SIP debit history
A row of 11 px dots: filled settled green for paid, hollow 2 px critical ring for bounced, followed by a mono legend spelling out the last four months ("Nov paid Dec FAILED").

## Do's and Don'ts

### Do:
- **Do** read every colour and the radius from the `:root` custom properties in `app/components/ui.py` and the Streamlit theme; add new values there first.
- **Do** keep corners at 3 px on every new surface.
- **Do** put every figure, date, ID and code in JetBrains Mono with tabular numerals, and money in Indian grouping.
- **Do** pair every severity colour with its glyph and uppercase word.
- **Do** keep one button pair: ink-blue primary, white outlined secondary; label buttons verb + object; step 1 px on hover, press 1 px on click, 160 ms `cubic-bezier(.16,1,.3,1)`.
- **Do** use Material Symbols (`:material/...:`) for navigation and button icons, and inline SVG for the severity glyphs, mark and shield.
- **Do** print a client-facing draft as an instrument with a MICR band, and cross it only after a human approves.
- **Do** keep the demo banner on every page.

### Don't:
- **Don't** use ink blue on anything that is not pressable.
- **Don't** use violet, purple or indigo.
- **Don't** add gradients, glassmorphism, grain, glows or resting shadows.
- **Don't** round corners beyond 4 px or make pill buttons.
- **Don't** signal severity with colour alone.
- **Don't** use emoji as icons.
- **Don't** spread the guilloché rule beyond amount boxes and instruments, or the crossing beyond approved drafts.
- **Don't** turn the shell dark; the rail is the only navy surface.
