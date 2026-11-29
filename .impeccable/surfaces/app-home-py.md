---
version: 1
slug: "app-home-py"
primary_target: "app/Home.py"
related_targets: ["app/pages","app/components/ui.py"]
---

# OpsPilot app UI (all Streamlit pages)

Scope: every page of the Streamlit app (Daily Ops Brief, Approval Queue, Client 360, ten module
pages, Audit Log, Rules & Settings, About). Mode: Operate. Viewer: the owner demoing to finance
interviewers on a laptop (1280–1920 px), ~3-minute walkthrough; desktop only.
Task: grasp each screen at a glance; see a finding, its maths, a human approving, the outcome.
Constraints: Streamlit stays (theme + CSS + custom HTML only); banner on every page; masked
PAN/phone; Indian number format; severity never colour-only; all tests keep passing.
Taste-skill rules applied by hand (its scripts need Node 22+): sharp radius (fintech), no violet,
buttons step on hover and press on click, one button pair, buttons as verb + object.

## Direction contract

THESIS: every finding is a payable instrument: its facts printed on a MICR-style band, cleared
only when a human crosses it. Refuses the dark trading-terminal dashboard and the pastel SaaS
card grid.

OWN-WORLD: security-ink navy #16325C shell rail; cheque-paper ground #F4F7F2 with white
#FFFFFF panels; guilloché tint #CFE0D3 as one fine rule on amount boxes and the instrument's top edge only; ink #15191E;
muted #5B6670; one action colour, ink blue #1D4E89, on pressable things only; severity critical
#B42318, high #B54708, warning #8A6100, info #475467, each with a filled / half / hollow /
outline glyph and a word. Flat colour, no gradients, glass or grain. One sans for UI, tabular
monospace for every figure and code. Sharp 2–4 px radii.

STORY: the viewer sees the morning's findings by desk, opens one, reads the exact facts and
maths, watches a human approve (the crossing), and after "Advance one day" sees the outcome
counted.

FIRST VIEWPORT: navy left rail (product mark, role, simulated date and time, navigation);
top: page title + date line + Advance controls at right; five KPI amount boxes in one row;
below, desk sections as ruled lists of findings (glyph, text, count, ₹), each with "Review" on
the right. Primary action: Advance one day (admin), top right.

FORM: Cheque & Draft Security Print, candidate 4 of my grounded list (ordered: pink market
paper, CAMS statement, bahi-khata ledger, cheque security print, railway chart, SEBI gazette,
file noting sheet). seed:9a92b32c9bd077dc. Raises: action-only accent (consumer app); flat
colour (zoo map); rank by weight/case on 1.125 scale (timetable rack); state without colour
(exposure record); one item owns focus (vertical feed). Signature move: the MICR facts band and
the A/C PAYEE crossing on approved drafts.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
