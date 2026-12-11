# Fridge to Fork design system

How the interface is built, and how to add to it without breaking it. The rules and their sources are in [`ui-defaults.md`](ui-defaults.md); this page is the map: what exists, where it lives and how to add one more.

Everything is in `frontend/`: Next.js 16, React 19, TypeScript, **CSS Modules only**. There is no Tailwind, no component library, no WebGL or canvas, and no animation library. Icons are `lucide-react`.

## Tokens (`app/globals.css`)

Light is `:root`, dark is `[data-theme="dark"]`. A component never hard-codes a colour, a duration or an easing: it uses a token, so both themes and the reduced-motion rule keep working.

| Group | Tokens | Notes |
|---|---|---|
| Surfaces | `--bg`, `--bg-secondary`, `--bg-card`, `--border` | Page, grey wells, cards, hairlines |
| Text | `--text-primary`, `--text-secondary`, `--text-muted` | All pass 4.5:1 on all three surfaces in both themes |
| Accent | `--orange` (fill), `--orange-dark`, `--orange-light` (tint), `--on-accent` (ink on an orange fill), `--accent-text` (orange text), `--accent-ui` (orange icons and marks), `--focus-ring` | Brand orange is 2.55:1 on white, so text and icons never use it on light |
| Status | `--success-text`, `--warn-text`, `--red-text` on `--success-tint`, `--warn-tint`, `--red-tint` | Amber means "unknown" and warnings, never success or failure |
| Controls | `--border-control` (3:1 field edge), `--press-overlay`, `--hover-overlay`, `--tap` (44px) | |
| Fixed alphas | `--white`, `--white-aNN`, `--black-aNN`, `--orange-aNN` | Theme independent. For the always-dark photo scan screen and overlays only. Anything that must follow the theme uses a semantic token |
| Space, type, radius | `--space-1` to `--space-12`, `--text-xs` to `--text-4xl`, `--weight-*`, `--radius-xs` to `--radius-xl`, `--radius-pill` | Off-scale values are not allowed |
| Elevation | `--shadow-1` to `--shadow-4` | Redeclared in dark with a higher alpha |
| Motion | `--dur-press` 120ms, `--dur-swap` 200ms, `--dur-move` 320ms, `--dur-sheet-in` 400ms, `--dur-sheet-out` 240ms; `--ease-standard`, `--ease-decelerate`, `--ease-accelerate`, `--ease-spring` | The spring is for the sheet, the tab indicator and the action bar only |
| Icons | `--icon-xs` to `--icon-xl` | Used through `<Icon size>` only |

Two things are checked by tests rather than by eye: `lib/phase5.test.ts` computes the contrast of every text, control and focus pair in both themes from `globals.css`, and fails if a stylesheet uses a literal brand colour, `ease` or a short literal duration in a transition.

## Components (`components/ui`)

Every state of every component is shown at `/dev/ui` (it exists under `next dev` only).

| Component | Use it for | Notes |
|---|---|---|
| `Button` | Any action. `variant`: primary (one per view), secondary, quiet, ghost. `size` md or sm, `loading`, `icon`, `fullWidth` | 44px high at md. Disabled is neutral, never faded orange. A loading button keeps its colour |
| `ButtonLink` | A navigation or `mailto:` that has to look like a button | Same classes as `Button`, rendered as `<a>` or Next `Link` |
| `IconButton` | A single icon action | `label` is required: it becomes the accessible name |
| `Chip` | A choice from a small set | Selected is a tint, an edge and a tick, never an orange fill |
| `Card` | A separate object, not a grouping of rows | Prefer hairline rows to nested boxes |
| `Sheet` | Anything that opens over the page | See the sheet rules below |
| `Stepper` | A quantity. Replaces every hand-made plus and minus | Announces its value politely |
| `SegmentedTabs` | Two or three views of one thing | One tab stop, arrow keys, Home and End, `tabpanel` |
| `ListRow` | A row with a title, a meta line and an end slot | |
| `Badge` | One status. Tones: neutral, accent, success, warning, danger | Text always says the status; colour is never the only signal |
| `Skeleton` | The shape of what is loading | Shaped like the final layout |
| `Toast` | A short confirmation, with undo only for local, reversible actions | Never for orders, coupons or cart calls |
| `EmptyState` | Nothing here yet: a title, one sentence, one action | |
| `Icon` | Every lucide icon | `<Icon icon={X} size="xl">`. A CSS class cannot size an icon: `svg.lucide { width: 1em }` wins |

Screen-level building blocks that are not generic live next to their screen (`components/results/OrderHistory.tsx` has `OrderRow`, `OrderGroup`, `OrderListSkeleton` and `StatusCard`).

### Sheet rules

- `dismissable={false}` blocks backdrop, Escape, swipe, Back and the close button together. Use it while an order is being placed and while its outcome is unknown or partial (`sheetLocked` in `lib/uiLogic.ts`). The outcome's own Close button still works.
- The total and the one action go in `footer`, so neither scrolls away.
- A closing sheet is `inert`; so is anything covered by one. Hidden UI leaves the tab order and the accessibility tree.
- A sheet's title is an `h2` and anything titled inside it is an `h3`. A full-page failure card is the page `h1`.
- Focus moves into the sheet on open and returns to the control that opened it on close. If that control disappears with the open (the account menu), park focus on a control that stays (`AccountMenu.openList`).
- No backdrop blur. It cost 7 fps when a sheet opened at 4x CPU throttle (43 against 50, median of 5 interleaved runs).

### Outcome rules

- Placed, unknown and failed are different screens with different words. **Unknown is never worded or styled as failed**, and it never animates.
- While an order is being placed nothing animates except a spinner.
- A failure says what happened in one sentence and offers one action. A typed dish that fails never says a scan failed.

## What animates, and what never does

Animate `transform` and `opacity` only. The one exception is the tick on "Order placed", which draws itself once with `stroke-dashoffset`.

| Animates | Never animates |
|---|---|
| Sheet in and out, the tab indicator, the action bar (spring) | An unknown or failed outcome |
| Screen changes: fade and lift 12px, `--dur-move` | Anything on a screen that is covered by another (`data-covered` pauses it and stops painting it) |
| The landing headline glint, once, dark theme only | A progress bar that is not real progress: no clock-driven bars, percentages or step lists |
| The scan line, the real progress bar and status lines on the scan wait | Anything on the checkout, payment or outcome screens that carries meaning by itself: motion there orients or confirms only |
| The results reveal: rows and the count-up, under 400ms in total | Anything under `prefers-reduced-motion: reduce` that is not essential |
| The Food tracking bar (a real percentage from Swiggy), as a transform | Layout properties (`top`, `left`, `width`, `height`) |

Reduced motion: a global rule in `globals.css` shortens every CSS animation and transition to nothing and stops loops after one iteration; a spinner is replaced by a slow fade in its own stylesheet; script-driven motion asks `prefersReducedMotion()` (`lib/motion.ts`) and renders the final value at once; `scrollIntoView` uses `behavior: 'auto'`.

## Accessibility rules the code relies on

- Every interactive element is at least 44 by 44 CSS px by its own size, not by a pseudo-element hit area. Inline links in a sentence are the only exception.
- Contrast: 4.5:1 for text, 3:1 for large text and for anything that identifies a control (field edge, focus ring, icon). Disabled controls keep 4.5:1: they are muted, not faded.
- A control named by an `aria-label` must contain its visible text (WCAG 2.5.3). Prefer no `aria-label` and a name from content; use `aria-describedby` for hints.
- Live regions are polite (`role="status"`), except an error the user must notice (`role="alert"`). Skeletons are `aria-hidden` and a status line says what is loading.
- Keyboard: a popover (the account menu) is a disclosure, not a modal: focus stays on the button, Tab walks into it, tabbing out or Escape closes it. A sheet traps focus (`hooks/useFocusTrap.ts`); Escape closes it only when it is dismissable.

## Adding a component

1. **Check it does not exist.** Look at the table above, then `components/results/OrderHistory.tsx` for list and status patterns.
2. **Build it from tokens.** A `Name.tsx` and a CSS Module next to it (or in `primitives.module.css` if it is a tiny primitive). No literal colours, durations, easings, radii or font sizes; no `outline: none` without a visible replacement; hover inside `@media (hover: hover)`.
3. **Make every state real:** default, hover, pressed, focus-visible, disabled, loading, error and empty, whichever apply. Every control is 44px by size.
4. **Give it a name.** An icon-only control takes a required `label`. Visible text is the accessible name.
5. **Motion:** `transform` and `opacity`, the duration and easing tokens, and a reduced-motion answer (the global rule covers durations; a loop needs its own).
6. **Hidden means inert.** If it can be off-screen or covered, it is unmounted, `inert` or `visibility: hidden`.
7. **Show it** in `app/dev/ui/page.dev.tsx` in every state.
8. **Test it.** Add a source-reading test in `lib/` for the rule a later edit could break (the repo has no DOM test runner). `npm test`, `npx tsc --noEmit` and `npm run lint` must stay clean.
9. **Look at it** at 390 and 320, dark and light, and run the accessibility and visual checks below.
10. **Document it** in this file and, if it adds a rule, in `ui-defaults.md`.

## Checks

| Check | Command | Where |
|---|---|---|
| Unit and source tests | `cd frontend && npm test` | Part of CI |
| Types and lint | `npx tsc --noEmit`, `npm run lint` | Lint has a baseline of 27 problems (10 errors) in older code |
| Visual regression | `npm run test:visual` (compare), `npm run test:visual -- --update` (refresh baselines) | `tests/visual/README.md`. Mock backend, 21 screens at 390 and 320, dark and light. Not part of `npm test` |
| Accessibility (axe) | Not in the repo. Phase 5 ran axe-core through Playwright from a scratch folder on every screen and state | Results are in the Phase 5 report |
| Bundle | Sum the gzipped `/_next/static` JS and CSS in `.next/server/app/<route>.html` | `README.md` has the current numbers |

## Deliberately not done

- **Privacy and Terms pages.** They are legal text. They need an owner and a lawyer, not a developer's draft. The footer links only to pages that exist.
- **An install prompt.** It is new behaviour (capturing `beforeinstallprompt`) and the browser's own install entry works with the manifest as it is.
- **A step timeline on order tracking.** Swiggy sends a status text, minutes left and (Food only) a percentage. Anything more would be invented.
- **Pull to refresh.** It fights the browser's own and the app has nothing to refresh that a button does not already do.
- **Sheet snap points.** The sheet is open or closed. A half-open sheet over an order total has no good reading.
- **Below 320 CSS px** (page zoom 200% on a 390 screen is 195px, on a 320 screen 160px): the landing page overflows by 14 and 31px (the servings row and the popular dishes grid have a minimum width) and the servings buttons shrink under 44px. Text size follows the browser setting since the move to rem; this width does not.
- **Replacing the `radiogroup` theme switch with true radio inputs.** Its buttons are each reachable by Tab and work with Enter and Space; arrow-key movement inside the group is not implemented.
