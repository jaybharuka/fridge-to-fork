# UI defaults for Fridge to Fork

Use this when briefing design work. Each rule was checked against the cited source; rules with no real backing were dropped (see the end).

**The app:** mobile first, one 480px column with 20px gutters, designed at 320px and 390px wide. Light is `:root`, dark is `[data-theme="dark"]`, and the theme follows the OS setting until the user toggles it. Rubik for headings (600 to 800), Nunito Sans for body (14px, line height 1.5). Colour comes from `--bg`, `--bg-secondary`, `--bg-card`, `--border`, `--text-primary`, `--text-secondary`, `--text-muted` and the orange accent `--orange` (#FC8019), `--orange-dark`, `--orange-light`. Spacing is `--space-1` to `--space-12` (4 to 48px), type is `--text-xs` to `--text-4xl`.

## Contrast
- Text needs 4.5:1 against the surface it sits on (page, card or secondary grey); large text (24px, or 18.66px bold) needs 3:1. Placeholder text counts. Disabled controls and logos are exempt. Do not round: 4.499 fails. [WCAG 1.4.3]
- Anything that identifies a control or carries meaning (icon, field border, checkbox, focus ring) needs 3:1 against its neighbour. Disabled controls are exempt. [WCAG 1.4.11]
- Never signal state by colour alone: add text or an icon. [WCAG 1.4.1]
- For this app: #FC8019 is strong on dark (6.5 to 7.5:1) but only 2.55:1 on light. Text and icons on an orange fill are `--on-accent` (#1A1A1A, 6.83:1 on #FC8019, 5.60 on `--orange-dark`), never white (2.55:1). Orange text and links on light are `--accent-text` (#A5530F, 4.6 to 5.5:1 on white, the greys and the orange tints; dark keeps #FC8019). Orange icons, borders and marks that need 3:1 are `--accent-ui` (#D46C15 on light, 3.2 to 3.5:1; #FC8019 on dark). Bright #FC8019 stays for fills and decoration. Rationale and the options not taken: `docs/design-proposals/orange-contrast.md`.
- Shipped values (light / dark): `--text-muted` #707070 / #888888 (4.7 to 5.4:1 on page, card and grey); `--success-text` #1B7A43 / #2ECC71 and `--red-text` #C41E1E / #FF8F8F for status text (use these, never `--success` or `--red`, as text colours); `--border-control` #8E8E8E / #6E6E6E for input borders (3:1 or more); `--focus-ring` #D46C15 / #FC8019.
- Check every new colour pair in both themes before it ships.

## Touch targets
- Aim for 44 by 44 CSS px on every tappable control. [Apple HIG default 44pt; WCAG 2.5.5, level AAA]
- Never below 24 by 24 CSS px. [WCAG 2.5.8, level AA; Apple's smallest control is 28pt]
- The visible control can be smaller than the hit area: Material draws a 40px button with a 48px touch area. Do the same with padding or a pseudo-element. [material-web touch-target]
- Links inside a sentence are exempt. [WCAG 2.5.8]

## Type and layout
- Smallest text is 11px at the default browser size (0.6875rem). [Apple HIG minimum 11pt; WCAG sets no minimum]
- Type is in `rem`, so the browser's font-size setting scales it (1rem is the browser default, 16px). `html` has no font-size of its own. Never write a `px` font-size: `frontend/lib/rem.test.ts` fails on it. Borders, radii, shadows and the 44px tap targets stay in px; line height stays unitless. Text must not be clipped, overlap or force sideways scroll at 20px, 24px and 32px base size (200% text) at 320 and 390 wide; a button label wraps rather than truncating, and a control that needs a height uses `min-height`.
- Content must work at 320px wide with no sideways scroll. [WCAG 1.4.10]
- Never lock zoom or fix the height of a text container; text must grow to 200%, and layouts must survive user line height 1.5, letter spacing 0.12em and word spacing 0.16em. [Apple HIG 200%; WCAG 1.4.12]
- Lines of 80 characters or fewer, paragraph line height 1.5. Tighter is fine on large headings (the 1.15 to 1.25 now used on 22 to 36px titles). [WCAG 1.4.8, level AAA]

## States
- Every control shows a keyboard focus ring. [WCAG 2.4.7, level AA] A solid 2px outline is the simplest way to meet 2.4.13, and it must have 3:1 against the surface behind it (the orange ring does on dark; on light the ring is `--focus-ring`, #D46C15, 3.5:1 on white). Never set `outline: none` without an equally visible replacement. [WCAG 2.4.13, 1.4.11]
- Put hover effects inside `@media (hover: hover)` so touch screens never get a stuck hover. [MDN hover]
- For hover and press feedback, Material uses an overlay: 8% for hover, 12% for focus and pressed. A reference value, not a requirement. [material-web md-sys-state]
- Disabled controls really are disabled (`disabled`), not just dimmed. They are muted, not faded: `--text-muted` on a neutral surface keeps 4.5:1, so no opacity on a disabled button, chip, icon button or stepper (Phase 5; the 50% opacity the chips and icon buttons had was about 2:1 on white). [house rule, from WCAG 1.4.3]
- Unavailable content the user still has to read (a coupon that does not apply, with its reason and terms) is not a disabled control: no opacity. Use `--text-muted` (4.5:1 or more), a different edge (dashed, no fill) and a text label such as "Not applicable", and leave out the button that cannot be used. [house rule, from WCAG 1.4.3 and 1.4.1]

## Motion
- Use the tokens: `--dur-press` 120ms (press feedback), `--dur-swap` 200ms (state change), `--dur-move` 320ms (something moves), `--dur-sheet-in` 400ms and `--dur-sheet-out` 240ms (leaving is quicker than arriving). Keep normal UI under 500ms (a house limit; Material allows up to 1000ms for full-screen moves). Linear progress bars are the exception. [Material 3 duration tokens]
- `--ease-standard` `cubic-bezier(0.2, 0, 0, 1)`, entering elements `--ease-decelerate` `(0, 0, 0, 1)`, leaving ones `--ease-accelerate` `(0.3, 0, 1, 1)`. `--ease-spring` (a `linear()` curve) is for the sheet, the tab indicator and the action bar only. The older `(0.4, 0, 0.2, 1)` used here is Material's legacy curve and is fine. [material-web md-sys-motion]
- Under `prefers-reduced-motion: reduce`, remove, shorten or replace non-essential motion, including smooth scrolling in CSS and in `scrollIntoView`. [WCAG 2.3.3, level AAA; MDN prefers-reduced-motion]

### Animation budget (React Bits experiment, 2026-11)
These rules were checked in a production build against a mock backend (Chrome, 320 and 390px, light and dark, reduced motion emulated). `frontend/lib/motion.test.ts` guards the ones a stylesheet edit could break.
- **Decorative animation is allowed here and nowhere else:** the landing headline (one glint, dark theme only, plays once), the scan wait (its existing scan line, real progress bar and status lines; no decorative glint on the bar) and the results reveal (rows and counts).
- **Checkout, outcome and Food screens** (replaces the earlier "stay static" rule, 2026-12): motion may orient or confirm there, but never carries meaning on its own. "Unknown" and "failed" outcomes never animate. While an order is being placed nothing animates except a spinner. Motion on hidden screens stays paused.
- **Reduced motion:** a CSS animation is switched off in the same stylesheet that defines it (`prefers-reduced-motion`). Script-driven motion (the results count-up) asks `prefersReducedMotion()` in `lib/motion.ts` and renders the final number from the first paint, because a CSS media query cannot stop a script.
- **Content first:** the text must be in the DOM and readable with no JS and no animation. Text is only made transparent (to show a gradient) inside `@supports`, the dark theme, `prefers-reduced-motion: no-preference` and `forced-colors: none`, so every other case keeps the plain colour. The light theme title is static: the sweep blended to a muddy brown there.
- **Contrast at every frame:** a gradient on text uses only colours that each pass 4.5:1 on the page (white title ink and #FC8019 on dark), so any blend of them passes too. Reasoned from the end colours and checked by eye on captured frames, not measured per frame.
- **Results reveal under 400ms:** rows run `--dur-swap` (200ms) with the last delay at 150ms, and the count-up is 350ms (`COUNT_UP_MS`). `lib/motion.test.ts` reads the tokens and fails over 400ms.
- **Bundle budget:** under 5 KB gzipped of added JS on the landing route. Measure by summing the gzipped `/_next/static` JS and CSS files listed in `.next/server/app/index.html` before and after. Measured for this change: +15 B JS, +163 B CSS. Prefer CSS and the Web Animations API; no WebGL, Three.js, OGL, GSAP or Tailwind, and no new dependency without asking.
- **Hidden or covered screens must not run animations.** If one screen is mounted behind another (the Results page sits behind the photo scan screen so its thumbnail is in place for the crossfade), mark it covered with `data-covered`, pause its endless loops (`animation-play-state: paused`) and skip painting it (`visibility: hidden`, keeping the one element the handoff needs). Leave short entrance animations alone so the reveal looks the same. Cost found in the scan wait: about 38 animations ran unseen, 15 to 30 fps at 4x CPU throttle on one day and 17 to 19 fps at 8x on another, against 56 to 89 fps once they stopped. Animate position with `transform`, not `top` or `left`, and use `will-change` only while the animation runs.
- **Wait copy must not lie:** never claim the scan is nearly done before it has finished. A scan runs 15 to 60s and the screen has no signal for how close it is, so no line says "almost done", "almost there" or "a few more seconds", and the line list settles on its last entry ("Thorough scans can take up to a minute") instead of wrapping to the first.
- **Source:** the headline glint follows the idea of React Bits "ShinyText" (reactbits.dev, MIT with Commons Clause, David Haz). No React Bits source is copied. If any is, keep its copyright and permission notice with the file.

## Scales (2026-12)
- Spacing, type, radius and weight in CSS come from `--space-*`, `--text-*`, `--radius-*` and `--weight-*`. Off-scale 6, 10 and 14px spacing, 15 and 17px text and 8, 12 and 16px corners were moved onto the scale. Exception: `.prefChip` padding, which keeps a chip the same width when ticked.
- Colours, durations and easings are tokens (Phase 5). Brand orange and white are `--orange` and `--white`; the always-dark screens and overlays use the fixed alpha ramps `--white-aNN`, `--black-aNN` and `--orange-aNN` (exact aliases of the literals they replaced); anything that must follow the theme uses a semantic token. A transition or finite animation names a `--dur-*` and an `--ease-*`; endless ambient loops (shimmer, pulse, scan line) keep their own timing. `lib/phase5.test.ts` fails on a literal `ease`, a short literal duration, `#fff` or `#FC8019` in a stylesheet.
- Left as literals on purpose: one-off colours on the always-dark scan screen (`#0a0a0a`, `#141414`), the status greens on the detected-item ticks, and 12 box-shadows that sit on photos or the sheet and need a theme-specific pair.
- Status colours: `--success-text`, `--warn-text`, `--red-text` on `--success-tint`, `--warn-tint`, `--red-tint`. Amber is for "unknown" and warnings, never for success or failure.

## Primitives (`components/ui`)
Button, IconButton, Chip, Card, Sheet, Stepper, SegmentedTabs, ListRow, Badge, Skeleton, Toast, EmptyState (and Icon). Every state is shown at `/dev/ui`, which exists under `next dev` only.
- One filled orange button per view. Disabled is neutral, not faded orange; a loading button keeps its colour.
- A chosen chip is a tint, an edge and a tick. Orange fills mean "act here".
- Tabs: one tab stop, arrow keys, Home and End, `aria-controls` and a `tabpanel`.
- Sheet: a swipe closes it only if it started with the content at the top. `dismissable={false}` blocks backdrop, Escape, swipe and close button together; use it while an order is being placed or its outcome is unknown. A closing sheet is `inert`.
- Hidden UI leaves the tab order and the accessibility tree (unmounted, `inert`, or `visibility: hidden`), never only faded or moved.
- Toast with undo only for local, reversible actions. Never for orders, coupons or cart calls.
- Copy: never show a percentage or a "ready" claim that is not computed; say the count. A typed dish that fails must not say a scan failed.
- When a pressed control is replaced or disabled, focus moves to the same action (Add to "+"), never to its opposite: a second Enter must not undo the first.
- `button { font: inherit }` is global. Inputs are not covered: a text input sets `font-family: inherit` itself.
- Check heights after changing padding: a field that was 44px only because of its padding gets `min-height: var(--tap)`.
- Lucide icons are sized with `<Icon size="xl">`, never a CSS class: `svg.lucide { width: 1em }` wins over any class, which is how the outcome icons were 14px for months.
- Order sheets pin the total and the one action in the Sheet `footer`, so neither scrolls away. Anything that must be seen before ordering (over budget) goes in the footer, not above the item list.
- Every control inside an order sheet is at least 44px high and wide, by size and not by a hidden hit area. Inline text links in a sentence are the only exception; give a link its own row instead.
- Back closes a sheet (history entry per open sheet, `useBackToClose`). While an order is placing, or its outcome is unknown or partial, Back, backdrop, Escape, swipe and the header X all do nothing: `sheetLocked` in `lib/uiLogic.ts`. The outcome's own Close button still works.
- The Stepper replaces every hand-made quantity control. "Skip", "Remove" and "See options" are `.tapBtn`.
- The tick on "Order placed" draws itself once with stroke-dashoffset, the one animated property that is not transform or opacity. It is a single 44px element and it is off under reduced motion.


## Landing, waits and results (2026-12, Phase 3)
- One badge per idea: no repeated "Optional" chips. Placeholders for dishes without a photo are one quiet icon, never a letter. Prefer hairline rows and spacing over boxes; a card only when the content is a separate object.
- "How it works" and other explainer copy uses our own words only: no figures, ratings, times or counts we do not compute.
- A wait never fakes progress. No clock-driven bar, percentage, step list or "almost done". Allowed: a status that names what the request is doing, real events (first look, step results), and reassurance driven by real elapsed time (20s: taking longer than usual, 45s: you can go back and try again). Skeletons are shaped like the final layout and use the shared `Skeleton`.
- Results are two groups, "To order" and "In your kitchen", with counts in the headings and no per-row badges. The group is the status; where a covered item came from is plain text under its quantity. A row's checked state alone decides its group.
- The action bar is pinned, says how many items are left to order, shows an "Estimated" total only when every item has a real price (never a partial sum, never 0), and says "Nothing is ordered yet." Hidden, it is `inert`: under a sheet, the lightbox or the photo scan screen.
- Failure states are a title, one sentence and one action (Try again). A typed dish never says a scan failed. An unknown outcome is never worded as a failure.
- Screen changes (landing, results, back) are plain CSS: `.screen-in` fades and lifts 12px in `--dur-move`, on opacity and transform only, with no fill after it ends (so fixed children are not re-anchored), and none under reduced motion.

## History, account and static pages (2026-12, Phase 4)
- Order rows (Instamart and Food) render through one `OrderRow`: item names lead, then restaurant (Food only) and time, the total at the right, Swiggy's status as a badge. The order id is a last resort when there are no items. Hairline rows, no boxes.
- The status card shows only what Swiggy sent: its status text, minutes left or its estimate, Delivered or Cancelled. A progress bar appears only for Food (it sends a percentage) and only while the order is live; Instamart never gets one. No step timeline, no times we compute. Cancelled is the failure tone, Delivered the done tone, and neither is "live".
- Buttons in sheets and forms are `Button` (or `ButtonLink` when the action is a navigation or a mailto). The old `.primary` and `.secondary` classes are gone.
- Controls are a real 44px, not a smaller control with a larger hit area: servings (two rows of four), the account button and its theme switch.
- The 404 and offline pages have a primary button home. Other static pages have a quiet one.
- Offline: the service worker answers a failed page load (navigations only) with the cached `/offline` page. API calls, scan streams and everything else are never intercepted.

## Hardening (2026-12, Phase 5)
- **Headings:** a page has one `h1` (the dish name; the recipe tab keeps a screen-reader-only one; a full-page failure card is the `h1`). A sheet's title is an `h2`; titles inside a sheet, such as an outcome's, are `h3`.
- **Names:** a control's accessible name contains its visible text (WCAG 2.5.3). The ingredient rows and their product matches have no `aria-label`: the name comes from the content, and the hint is `aria-describedby`.
- **Focus:** a sheet returns focus to its opener. When the opener unmounts with the open (a menu item), focus is parked on the control that stays first.
- **Inert:** everything hidden or covered is `inert`, including the closed fridge lightbox.
- **No backdrop blur.** Measured at 4x CPU throttle, 390 dark, 5 interleaved runs each (median): sheet open 43 fps with the blur and 50 without (worst frame 183 and 150 ms); sheet close 53 and 58. An earlier, noisier pair of runs showed a larger gap in the same direction. The header, the sheet backdrop and the lightbox no longer blur; the scrim and the 92% header background carry the separation.
- **All-caps labels** are for short noun headings only (How it works, Popular right now, Cook again, Your fridge). Field labels and questions are sentence case at 12px (A dish in mind, For how many people?, Food preferences, address and report fields, and the Instamart sheet's Coupons, Pay with and Looking for something else?). The longest all-caps label found was 27 characters and four words; at 11px with tracking that is the least readable form, so the rule is three words or fewer and never a question.
- **Disabled:** muted, not faded (see States).
- **Targets:** the header logo is a real 44px button.
- **Zoom:** the layout holds at 320 CSS px and under page zoom to 200%. Type is in px, so the browser's font-size setting is not followed (see `docs/design-system.md`).
- **Checks:** `lib/phase5.test.ts` (headings, inert, names, tokens, motion tokens, contrast of every token pair in both themes) and the visual suite in `tests/visual/`.

## Dropped (no real backing)
Card radius of 8px at most (this app uses 14 to 24px), an 8% hover lightness change, avoiding pure white on dark, the letter-spacing by size table, 65ch line length, a 10px text minimum, a 16px icon minimum, icon stroke weights, and everything about Pencil.dev, `.pen` files, scaffolds and sidebar layouts.

Sources: WCAG 2.2 Understanding pages 1.4.1, 1.4.3, 1.4.8, 1.4.10, 1.4.11, 1.4.12, 2.3.3, 2.4.7, 2.4.13, 2.5.5, 2.5.8 (w3.org/WAI/WCAG22/Understanding); Apple Human Interface Guidelines, Accessibility; Material Web token and touch-target source (github.com/material-components/material-web); MDN `prefers-reduced-motion` and `hover`.

Some rules were adapted from PencilPlaybook (MIT, stevembarclay/pencilplaybook) after verification.
