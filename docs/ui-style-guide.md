# UI style guide

UnStickCode should feel like a calm, well-made professional tool that happens
to be friendly to beginners: think JetBrains Fleet, Linear or VS Code, not a
landing page. Every screen must look hand-designed and consistent.

## Do

* Read every colour from `current_palette()` (`ui/theme/palette.py`). Never
  hard-code hex values in widgets.
* Use the global stylesheet variants instead of per-widget styles:
  `setProperty("variant", "primary" | "ghost" | "danger" | "subtle")` on buttons,
  `setProperty("role", "title" | "heading" | "muted" | "caption" | "badge")` on labels,
  `setProperty("card", True)` on frames.
* Fonts: Inter for UI (13 px body, 11 px captions, 15 px panel titles, 20 px page
  headings, weight 600 for titles), JetBrains Mono for code (14 px default).
* Spacing on a 4 px grid; most gaps 8 px, panel padding 12 px, page padding 24 px.
* Radii: 4 px chips, 6 px controls, 10 px cards.
* Panel headers: 32 px tall, 11 px uppercase label with 0.6 px letter spacing in
  `text_muted`, actions as 16 px ghost icon buttons on the right.
* Icons: bundled Lucide SVGs (1.75 px stroke) at 16–18 px in `text_secondary`;
  the active item uses `text_primary` or `accent`.
* The amber accent is precious: primary action (Run / Check), the execution
  pointer, focus rings, the active tab underline, progress bars. Nothing else.
* Status colours (`success`, `error`, `warning`, `info`) with their `*_soft`
  backgrounds for chips and banners.
* Motion: 120–200 ms ease-out. Value-change flashes fade over ~600 ms.
* Copy: short, plain, sentence case, second person for the tutor ("Your loop
  stops one item early."). Explain, don't scold.
* Empty states: one muted sentence plus at most one action button.

## Don't

* No gradients, glows, glassmorphism, neon, heavy drop shadows or purple-blue
  "AI" palettes.
* No emoji in the interface, no sparkles icons, no "AI-powered" wording.
* No chat bubbles with avatars; the tutor shows compact message cards with a
  small type label (Hint · Level 2, Explanation, Question).
* No random accent colours per widget, no fully rounded pill buttons except
  small status chips.
* No placeholder lorem ipsum or fake data in shipped screens.
