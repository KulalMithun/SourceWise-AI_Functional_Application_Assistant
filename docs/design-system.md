# Design System

Purpose: define the colors, typography, radii, elevation, and motion tokens used across the SourceWise web UI.
Audience: frontend contributors and reviewers auditing visual consistency and accessibility.

A live interactive reference is available at `/design-system` in the web app.

## Tokens (`apps/web/src/styles/globals.css`)

- **Light Neutrals**: Background `#F5F7FB`, Surface `#FFFFFF`, Subtle `#F1F5F9`, Borders `#E2E8F0`, Primary Text `#0F172A`, Secondary Text `#475569`, Muted Text `#526075`.
- **Dark Neutrals**: Background `#0B1220`, Surface `#111827`, Subtle `#1E293B`, Borders `#1E293B`, Primary Text `#F8FAFC`, Secondary Text `#CBD5E1`, Muted Text `#94A3B8`.
- **Single Accent**: `#1E4FD8` (light) / `#60A5FA` (dark) with soft accent washes `#E8EFFD` (light) / `#13203D` (dark), reserved for primary buttons, links, active navigation, active tab/graph highlights, and focus rings.
- **Semantic Pill Badges**: Success `#15803D`, Warning `#B45309`, Danger `#B91C1C`, Info `#1D4ED8`, rendered as full pills with explicit text labels (for example `Confidence: High`).
- **Typography**: Self-hosted `Inter` (`@fontsource/inter`) and `JetBrains Mono` (`@fontsource/jetbrains-mono`); scale `12, 13, 15, 17, 20, 24, 30, 36` px (`15px` desktop body / `16px` mobile body, `1.6` body line-height, `1.25` heading line-height), `tabular-nums` for counts/SHAs/timings, `70ch` prose measure.
- **Spacing, Radii & Elevation**: 4px spacing grid, `264px` desktop sidebar, `64px` top bar, `1280px` max content width; `8px` controls (`rounded-control`), `12px` panels (`rounded-panel`), `16px` dialogs (`rounded-dialog`), `9999px` badges; 3 layered low-opacity shadows (`--shadow-1`, `--shadow-2`, `--shadow-3`).
- **Motion**: Durations `140ms` (`--motion-fast`), `220ms` (`--motion-base`), `280ms` (`--motion-slow`) with `cubic-bezier(0.2, 0.8, 0.2, 1)`. Transitions animate `transform` and `opacity` (plus progress widths and accordion reveals). Every transition and animation is disabled when `prefers-reduced-motion: reduce` is active.
