# Orange contrast: options and the decision (UI audit findings 1 and 2)

Renders of the real screens at 390px with each option's colours injected into the live DOM (landing with a dish typed, the results order buttons, the Instamart sheet). Nothing in the app was changed. "Today" is the app after batch 1.

## Decision (2026-10-10): Option X plus darker orange text on light

Built as tokens in `frontend/app/globals.css`: `--on-accent` #1A1A1A, `--accent-text` (#A5530F on light, #FC8019 on dark), `--accent-text-hover`, `--accent-ui` (#D46C15 on light, #FC8019 on dark). The fill stays #FC8019.

- **Why X:** it keeps the brand orange exactly and passes at every size (6.83:1 on #FC8019, 5.60 on the hover shade, 4.66 on the pressed shade). The cost is that the buttons read as dark-on-orange instead of white-on-orange.
- **Why not Y (white on #B85D12):** the fill turns burnt orange, a different colour from the bright orange used for icons, borders and the logo beside it, and it is muddier on dark (4.21:1 against the page).
- **Why not Z (white on #E57417):** 3.05:1 passes only for large text (24px, or 18.66px at weight 700). Several labels are smaller, and at 19px the long review-cart label wraps, so small lines on the fill would still fail.
- **Orange text on light:** the mockup value was #AE5811 (4.58 to 5.00:1). Three tinted surfaces (the 12 to 15% orange tint of the secondary button, the active suggestion row and the live chip) measured 4.35 to 4.47:1 with it, so the shipped value is #A5530F (4.6 to 5.5:1 everywhere). Change `--accent-text` in one place to tune it.
- **Outline borders** (secondary buttons, the "Order the dish" card, coupon Apply) now use `--accent-ui` at full strength, 3.53:1 on white; the old 30 to 40% alpha border was 1.33:1. This is the one visible change in dark (1.68 to 7.52:1).

| file | what it shows |
|---|---|
| today-dark.jpg, today-light.jpg | white text on #FC8019 (2.55:1), orange text on light (2.55:1) |
| option-x-dark.jpg, option-x-light.jpg | orange fill kept, text and icons on it #1A1A1A |
| option-y-dark.jpg, option-y-light.jpg | white text kept, fill #B85D12 |
| option-z-dark.jpg, option-z-light.jpg | fill #E57417, white 19px bold labels |
| orange-text-light-AE5811.jpg | orange text, links and outline buttons on the light theme in #AE5811, fills unchanged (dark theme is identical to today-dark.jpg) |

## Numbers

| option | text on fill | fill against the page | WCAG status |
|---|---|---|---|
| today | white 2.55:1 | 2.55 light, 7.52 dark | fails 4.5:1 and 3:1 |
| X | #1A1A1A 6.83:1 (hover #E8700A: 5.60:1) | unchanged | passes AA with margin |
| Y | white 4.55:1 | 4.55 light, 4.21 dark | passes AA, narrowly |
| Z | white 3.05:1 | 3.05 light, 6.28 dark | passes only for large text |
| orange text #AE5811 | n/a | on white 5.00, on #F8F8F8 4.70, on the orange tint 4.58 | passes AA for all text sizes |

## What each costs

**X, near-black text on the orange fill.** The brand orange stays exactly as it is, so the app keeps its energy. The cost is the label colour: every primary button (about 21 rules: Get recipe, Review cart, Place order, the order cards, the active servings pill, the skip link) turns from white to near-black, and icons and subtitles inside those buttons follow. It reads like a sticker or a warning label rather than the white-on-orange Swiggy look. Hover (#E8700A) still passes at 5.6:1.

**Y, white text on a darker fill (#B85D12).** The honest description: it is a burnt orange, closer to terracotta or caramel than to the bright orange. Next to the bright orange icons, tab underline and links that stay as they are, the buttons look like a different brand colour, and on the dark theme the fill is muddier against the page (4.21:1 versus 7.52:1 today). It only just clears AA (4.55:1), so a hover state needs a still darker value. This is the biggest change to how the app feels.

**Z, middle fill (#E57417) with large bold labels.** WCAG 1.4.3 lets large text pass at 3:1. Large means at least 24px at any weight, or at least 18.66px (14pt) at bold weight 700 or more. Today's labels are 13 to 17px, so the render raises them to 19px bold. Costs seen in the render: "Review cart · 3 items · about ₹135" wraps to two lines at 390px, the order card titles grow and wrap, and every small line on the fill (for example "paneer, capsicum, coriander" at 13px) still fails because it is not large text. At 320px it is worse. I do not recommend it: it only works for one-line labels and needs larger type everywhere.

**Orange text on light, #AE5811.** Links such as "See 3 options" and "Change", outline buttons, the active tab and the Swiggy links turn from bright orange to a brown orange on the light theme only (4.58 to 5.00:1 on every light surface). The dark theme is unchanged. Icons and borders only need 3:1, so they could stay lighter (for example #D46C15, the colour batch 1 uses for the light-theme focus ring, 3.2:1), which keeps the outline buttons from looking brown.

## Lean (your choice, not applied)

X for the fills, because it passes with the widest margin and leaves the brand orange untouched, plus #AE5811 for orange text on light. Y is the option to pick if the white-on-orange look matters more than the exact orange.
