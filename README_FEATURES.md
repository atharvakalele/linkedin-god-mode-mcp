# LinkedIn God-Mode: Advanced DOM Orchestration & MCP Server

## 🚀 Overview
This project represents a highly resilient, "God-Mode" automation layer for LinkedIn, built as an **MCP (Model Context Protocol)** server. While many automation tools fail due to LinkedIn's dynamic DOM and strict React-state requirements, this server implements **12 specific robustness fixes** and a **macro-abstraction layer** to ensure bulletproof execution.

## 🛠 Core Technical Features

### 1. React Synthetic Event Injection
LinkedIn's UI relies on React-controlled inputs (synthetic events). Simply setting an input's `.value` in the DOM does not trigger the internal React state change.
- **The Solution:** We implemented a "Synthetic Bridge" using JavaScript's native Property Descriptors to bypass React's standard listeners and force-trigger `input` and `change` events. This is critical for features like **Skills Autocomplete**, where the backend search only fires on precise event patterns.

### 2. Sticky Header Dodging (Dynamic Intercept Handling)
LinkedIn's sticky navigation bar often intercepts clicks on elements underneath it (e.g., the "Save" button in a modal).
- **The Solution:** A dedicated `force_click` action that uses `scroll_into_view_if_needed({block: 'center'})` followed by a fallback JavaScript-based `.click()` if Playwright's standard pointer interaction is intercepted.

### 3. Label-Based Field Discovery
LinkedIn IDs (e.g., `:r1i:`) are dynamically generated and highly fragile. 
- **The Solution:** The server utilizes **Surgical DOM Traversal** to locate fields by their human-readable labels (e.g., "Industry*", "Headline*", "First Name") using relative sibling/parent scanning. This allows for "One-Shot" updates that work regardless of underlying ID shifts.

### 4. ProseMirror Compatibility (Rich Text Editing)
Description fields (Experience, About) use the ProseMirror rich-text framework, which breaks under standard `.fill()` commands.
- **The Solution:** We implemented a `select_all_and_delete` + character-by-character `type` sequence with **Auto-Scaled Timeouts**. The typing speed automatically adjusts based on the payload size to prevent race conditions with the ProseMirror editor.

## 🏗 MCP Macro Tools (One-Shot Control)
We abstracted low-level primitives into high-level, single-shot parameterized tools to optimize token usage and minimize AI orchestration effort:

- **`update_intro`**: Updates Name, Headline, and Industry in a single modal interaction.
- **`update_experience_description`**: Directly routes to experience sub-pages, bypassing main-page lazy loading.
- **`add_skills_to_experience`**: An automated loop that handles the entire "+ Add skill" dropdown sequence programmatically.
- **`update_about_section`**: Handles the full lifecycle of the About modal.

## 📦 Architecture
- **Language:** Python (FastMCP)
- **Engine:** Playwright (Chromium)
- **State Management:** Persistent Edge Session directory to maintain login status.
- **Reporting:** Automatic timestamped screenshot storage for visual verification.

---
*Created as a demonstration of high-complexity DOM automation and resilient browser orchestration.*
