# Design System

SourceWise uses a calm, high-density enterprise aesthetic tuned for Project Managers and Business Analysts reviewing live evidence during client meetings. A live interactive reference is available at `/design-system` in the web app.

## Tokens (`apps/web/src/styles/globals.css`)

- **Light Neutrals**: Background `#F8FAFC`, Surface `#FFFFFF`, Subtle `#F1F5F9`, Borders `#E2E8F0`, Primary Text `#0F172A`, Secondary Text `#475569`.
- **Dark Neutrals**: Background `#0B1220`, Surface `#111827`, Subtle `#1E293B`, Borders `#1E293B`, Primary Text `#F8FAFC`, Secondary Text `#CBD5E1`.
- **Single Accent**: `#1E4FD8` (light) / `#3B82F6` (dark) reserved strictly for primary buttons, links, active navigation, and focus rings.
- **Semantic Muted Badges**: Success `#15803D`, Warning `#B45309`, Danger `#B91C1C`, Info `#1D4ED8`, paired with explicit text labels (e.g., `Confidence: High`).
- **Typography**: Self-hosted `Inter` (`@fontsource/inter`) and `JetBrains Mono` (`@fontsource/jetbrains-mono`), `tabular-nums` for counts/SHAs/timings, `70ch` prose measure.
- **Spacing & Motion**: 4px spacing grid, `6px` control radius, `8px` panel radius, `1px` borders, functional transitions ≤150ms ease-out, zero motion when `prefers-reduced-motion: reduce` is enabled.
