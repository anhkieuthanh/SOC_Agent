---
name: AI-BID Compliance Assistant
description: A high-performance, real-time RFP compliance review workspace.
colors:
  primary: "#6366f1"
  primary-hover: "#4f46e5"
  neutral-bg: "#090d16"
  surface: "#111827"
  text-primary: "#f8fafc"
  text-secondary: "#94a3b8"
  text-muted: "#64748b"
  success: "#10b981"
  warning: "#f59e0b"
  danger: "#ef4444"
typography:
  display:
    fontFamily: "Outfit, system-ui, sans-serif"
    fontSize: "clamp(2rem, 5vw, 4rem)"
    fontWeight: 600
    lineHeight: 1.1
    letterSpacing: "-0.02em"
  body:
    fontFamily: "Plus Jakarta Sans, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.6
rounded:
  sm: "4px"
  md: "8px"
  lg: "12px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.md}"
    padding: "10px 20px"
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
  card:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.lg}"
    padding: "24px"
---

# Design System: AI-BID Compliance Assistant

## 1. Overview

**Creative North Star: "The Kinetic Control Deck"**

The AI-BID workspace is designed like a high-performance control deck: compact, information-dense, responsive, and visually alive. The interface balances high-utility compliance review workflows with fluid animation feedback, ensuring the Bidding Engineer is always in control and aware of background operations.

The aesthetic philosophy uses translucent dark glass layers overlaying deep space backgrounds, illuminated by responsive cybernetic glows. We explicitly reject static, dull corporate boxes, flat gray spreadsheets, and hidden background processes.

**Key Characteristics:**
- High-density layouts optimized for quick visual scanning of requirement grids.
- Active system status visibility (real-time progress, file parsing, and vector ingestion tickers).
- Tactile hover responses with subtle, glowing borders and interactive card shifts.

---

## 2. Colors

The color palette utilizes a dark, immersive background contrasted with a vibrant Cybernetic Indigo primary accent and clear semantic status indicators.

### Primary
- **Cybernetic Indigo** (#6366f1): The core action and brand identifier. Used for key action items, upload zones, primary triggers, and workspace focus highlights.
- **Cybernetic Indigo Hover** (#4f46e5): Deepened state tint for responsive buttons and active selections.

### Neutral
- **Deep Obsidian Space** (#090d16): Base body background.
- **Surface Gray** (#111827): Translucent container backgrounds layered with opacity.
- **Nebula Slate White** (#f8fafc): Primary text ink ensuring high legibility.
- **Slate Secondary** (#94a3b8): Secondary text ink.
- **Slate Muted** (#64748b): Inactive tabs, placeholder text, and secondary details.

### Semantic
- **Success Mint** (#10b981): Approved state tags and verified indicators.
- **Warning Amber** (#f59e0b): Pending review indicators.
- **Danger Crimson** (#ef4444): Reject state triggers and fatal errors.

### Named Rules
**The Rare Glow Rule.** Cybernetic Indigo is a high-energy accent. It must be used on ≤10% of any single viewport. Its impact lies in its constraint; overusing it dilutes its semantic priority.

---

## 3. Typography

**Display Font:** Outfit (fallback system sans-serif)
**Body Font:** Plus Jakarta Sans (fallback system sans-serif)

The display hierarchy pairs the clean, geometric Outfit face for headings with the warm, open spacing of Plus Jakarta Sans for high-density body prose and data grids.

### Hierarchy
- **Display** (Outfit, weight 600, size clamp(2rem, 5vw, 4rem), line-height 1.1): Used for display headers and main hero metrics.
- **Headline** (Outfit, weight 600, size 24px, line-height 1.2): Used for primary section titles.
- **Title** (Outfit, weight 500, size 18px, line-height 1.3): Used for subheadings and card headers.
- **Body** (Plus Jakarta Sans, weight 400, size 14px, line-height 1.6): Used for core prose and requirement text. Maximum line length capped at 75ch.
- **Label** (Plus Jakarta Sans, weight 500, size 12px, letter-spacing 0.05em, uppercase): Used for tags, micro-labels, and column headers.

### Named Rules
**The Balanced Headers Rule.** All displaying h1, h2, and h3 header elements must include `text-wrap: balance` to prevent awkward, single-word line wraps.

---

## 4. Elevation

The Elevation system relies on Flat Glass with Active Glows. Instead of using heavy drop shadows, depth is communicated through translucent container backdrops, clean borders, and glows that respond to state shifts.

### Shadow Vocabulary
- **Active Glow** (`box-shadow: 0 0 12px rgba(99, 102, 241, 0.2)`): Used on primary button focus, input active states, and hovered compliance items.
- **System Shadow** (`box-shadow: 0 10px 25px rgba(0, 0, 0, 0.3)`): Ambient drop-shadow used to float modals and slide-out sheets over the workspace.

### Named Rules
**The Flat-At-Rest Rule.** All cards and table containers remain flat, without shadows or borders glows at rest. Active glows are reserved strictly as transient feedback on hover, drag, focus, or loading.

---

## 5. Components

### Buttons
- **Shape:** Soft-cornered rectangle (8px radius).
- **Primary:** cybernetic indigo background, padding 10px 20px, text size 14px, weight 500.
- **Hover / Focus:** transitions background color to primary-hover and triggers active glow shadows.

### Cards / Containers
- **Corner Style:** Rounded (12px corner radius).
- **Background:** translucent surface gray (#111827) with 70% opacity.
- **Border:** 1px solid border (#ffffff with 8% opacity).
- **Internal Padding:** 24px layout gaps.

### Inputs / Fields
- **Style:** 1px outline (#ffffff with 12% opacity), background (#090d16), radius 8px.
- **Focus:** borders transition to cybernetic indigo (#6366f1) and active glow is applied.

### Table Rows
- **Layout:** virtualized linear rows, compact padding.
- **States:** `PENDING_REVIEW` displays warning amber outlines; `APPROVED` displays success mint borders; `REJECTED` displays danger crimson borders.

---

## 6. Do's and Don'ts

### Do:
- **Do** expose all background processes (file uploading, vector indexing, Hindsight synchronization) in real-time using kinetic progress indicators.
- **Do** use `text-wrap: balance` on headings to avoid orphans.
- **Do** maintain a strict 4.5:1 text-to-background contrast ratio for all data rows.

### Don't:
- **Don't** use side-stripe borders (border-left/right > 1px) on status cards or table rows. Use full borders or background opacity shifts.
- **Don't** use text gradients (background-clip: text with a gradient color). Keep typography solid.
- **Don't** use over-rounded corners (border-radius > 12px) for structural cards, workspace panels, or containers.
- **Don't** hide background engine activity. Never leave the bidding engineer wondering if a task is running or completed.
