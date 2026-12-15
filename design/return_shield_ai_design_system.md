---
name: "Return Shield AI"
description: "Calm, precise enterprise fraud investigation and risk intelligence design system for e-commerce operations."
---

## Overview

Return Shield AI is a high-density enterprise fraud investigation and risk intelligence platform built for e-commerce fraud analysts, investigation supervisors, and system administrators. The visual language is modeled after mature financial and developer operations tools (Stripe Dashboard, Linear, Datadog, Sentry): calm, structured, legible, and commercially credible.

The interface prioritizes scannable data tables, clear risk hierarchy, and multi-panel investigative workflows over decorative visual effects. Surfaces are crisp and flat, separated by subtle 1px borders rather than heavy shadows. Color is used strictly to communicate meaning—never as ambient decoration.

## Colors

The palette pairs warm off-white and crisp white operational surfaces with a deep charcoal navigation sidebar (`#202833`) and a muted corporate blue (`#315F91`) primary action accent. Risk levels use restrained, accessible semantic tones: muted green for low risk, muted amber for medium risk, muted red-orange for high risk, and deep red for critical risk.

- **Primary:** Muted corporate blue (`#315F91`) for primary actions, active links, and focus rings.
- **Surfaces:** Warm off-white (`#F7F8FA`) canvas, pure white (`#FFFFFF`) primary cards and tables, and soft neutral grey (`#F1F3F5`) secondary containers.
- **Navigation:** Deep charcoal (`#202833`) fixed left sidebar with high-contrast light text.
- **Risk Semantics:** Muted green (`#39795D`), muted amber (`#B78132`), muted red-orange (`#C65B4B`), and deep red (`#A83E43`) paired with tinted background containers for accessible badge contrast.

```yaml
colors:
  background: "#F7F8FA"
  on-background: "#202833"
  surface: "#FFFFFF"
  on-surface: "#202833"
  surface-secondary: "#F1F3F5"
  on-surface-secondary: "#202833"
  surface-hover: "#EAEEF2"
  sidebar: "#202833"
  on-sidebar: "#F7F8FA"
  sidebar-muted: "#2B3544"
  on-sidebar-muted: "#CBD2DC"
  sidebar-border: "#323D4D"
  primary: "#315F91"
  on-primary: "#FFFFFF"
  primary-hover: "#274D76"
  primary-container: "#EAF1FF"
  on-primary-container: "#144979"
  text-primary: "#202833"
  text-secondary: "#676F7C"
  text-muted: "#5A6370"
  border: "#E1E5EA"
  border-strong: "#C8CFD8"
  risk-low: "#39795D"
  on-risk-low: "#FFFFFF"
  risk-low-bg: "#EDF6F1"
  risk-low-text: "#265440"
  risk-medium: "#B78132"
  on-risk-medium: "#1A1C1F"
  risk-medium-bg: "#FBF4E8"
  risk-medium-text: "#7D5802"
  risk-high: "#C65B4B"
  on-risk-high: "#0F1112"
  risk-high-bg: "#FDF0EE"
  risk-high-text: "#9E3B2D"
  risk-critical: "#A83E43"
  on-risk-critical: "#FFFFFF"
  risk-critical-bg: "#FBECEE"
  risk-critical-text: "#8B2D32"
```

## Typography

Typography is designed for dense tables, multi-column investigation workspaces, and rapid numerical scanning. **Inter** serves both headings and functional UI copy with tight tracking on page titles and `tabular-nums` on all metrics, currency (`₹`), timestamps, and IDs. **Spline Sans Mono** is used for claim IDs, hashes, IP addresses, and audit references.

Icons: Lucide

```yaml
typography:
  headline-lg:
    fontFamily: "Inter"
    fontSize: 24px
    fontWeight: 600
    lineHeight: 32px
    letterSpacing: -0.4px
  headline-md:
    fontFamily: "Inter"
    fontSize: 20px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.3px
  title-lg:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.15px
  title-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: -0.1px
  title-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 600
    lineHeight: 18px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  body-md:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 16px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.1px
  label-sm:
    fontFamily: "Inter"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 14px
    letterSpacing: 0.4px
  mono-md:
    fontFamily: "Spline Sans Mono"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  mono-sm:
    fontFamily: "Spline Sans Mono"
    fontSize: 11px
    fontWeight: 400
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

The application uses a persistent **App Shell** with a fixed 240px left charcoal sidebar, a compact 56px top navigation bar, and a fluid main content area optimized for 1440px desktop viewports while adapting cleanly to tablet and smaller screens. A strict 4px/8px spacing grid keeps tables, forms, and multi-column investigation panels aligned.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 12px
  gutter-lg: 16px
  gutter-xl: 24px
  section: 32px
  page-margin: 24px
```

## Elevation & Depth

Hierarchy relies on **tonal surface contrast and crisp 1px borders** (`#E1E5EA`) rather than heavy drop shadows. Primary panels sit on `#FFFFFF` over the `#F7F8FA` canvas. Subtle shadows are reserved exclusively for dropdown menus, tooltips, and modal dialogs. No glassmorphism, backdrop blurs, or glowing borders are permitted.

## Shapes

Corner radii are restrained and functional. Cards, panels, and tables use a crisp 6px–8px radius; inputs, buttons, and table tags use 4px–6px; only status pills and user avatars use full rounding.

```yaml
rounded:
  xs: 4px
  sm: 6px
  DEFAULT: 8px
  md: 8px
  lg: 10px
  full: 9999px
```

## Motion & Micro-interaction

Transitions are brisk and utilitarian—100ms for button/row hover states and 180ms for drawer or modal entry. Nothing loops, pulses, or animates decoratively.

```yaml
motion:
  state-change:
    duration: 100ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 180ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 120ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

Copy is clinical, objective, and neutral—written for fraud investigators making high-stakes decisions.

- **Tone:** Objective, evidentiary, and restrained. Never accuse a customer directly; report observed signals, inferred patterns, and hypotheses with supporting evidence references.
- **Capitalisation:** Sentence case for headings, labels, and buttons; uppercase tracking only for compact table column headers and sidebar group labels.
- **Numbers & Dates:** Indian Rupee (`₹`) formatting with `tabular-nums` (e.g., `₹4,999`, `₹1,24,500`), DD MMM YYYY dates (e.g., `14 Dec 2026`), and 24-hour timestamps (`14:22 IST`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`

## Do's and Don'ts

- **Do** use `#F7F8FA` canvas, `#FFFFFF` panels, `#202833` sidebar, and `#315F91` primary actions consistently across all screens.
- **Do** keep human analysts in final authority—frame AI/agent outputs as supporting findings (`OBSERVED`, `INFERRED`, `HYPOTHESIS`) rather than automated accusations.
- **Don't** use purple, violet, magenta, pink, or neon cyan gradients, glowing borders, glassmorphism, or decorative AI/robot/brain graphics.
- **Don't** invent fake model accuracy percentages or unverified financial savings claims.
