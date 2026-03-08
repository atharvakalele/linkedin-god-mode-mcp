import os
import sys
import json
import logging
import asyncio
import subprocess
import time
from pathlib import Path
from fastmcp import FastMCP
from playwright.async_api import async_playwright

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

mcp = FastMCP("linkedin-god-mode")

SESSION_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "linkedin_session")
SCREENSHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")
os.makedirs(SESSION_DIR, exist_ok=True)
os.makedirs(SCREENSHOT_DIR, exist_ok=True)

class State:
    playwright = None
    browser_context = None
    main_page = None
    setup_context = None
    resolved_profile_url = None  # FIX #10: Cache the full /in/username/ URL

state = State()

# ─── Resource Blocker ────────────────────────────────────────────────
# FIX #1 (from earlier): CSS is ALLOWED. Only block images, media, fonts.
async def block_resources(route):
    """Speed optimization: block heavy resources in the background tab."""
    if route.request.resource_type in ["image", "media", "font"]:
        await route.abort()
    else:
        await route.continue_()

# ─── Session Management ─────────────────────────────────────────────
async def ensure_active_session():
    """Ensures the headless background tab is running and connected."""
    if state.main_page is not None and not state.main_page.is_closed():
        return state.main_page
        
    logging.info("Initializing background God-Mode connection...")
    if not state.playwright:
        state.playwright = await async_playwright().start()
        
    for _ in range(3):
        try:
            state.browser_context = await state.playwright.chromium.launch_persistent_context(
                user_data_dir=SESSION_DIR,
                headless=True,
                channel="msedge",
                viewport={"width": 1280, "height": 800},
                args=["--disable-blink-features=AutomationControlled", "--mute-audio"],
            )
            state.main_page = await state.browser_context.new_page()
            await state.main_page.route("**/*", block_resources)
            
            # Nav to LinkedIn to verify session
            await state.main_page.goto("https://www.linkedin.com/in/me/", wait_until="commit")
            # FIX #10: Cache the resolved full profile URL
            await state.main_page.wait_for_timeout(2000)
            state.resolved_profile_url = state.main_page.url
            logging.info(f"Resolved profile URL: {state.resolved_profile_url}")
            return state.main_page
        except Exception as e:
            if "Pass --user-data-dir=" in str(e) or "EBUSY" in str(e):
                logging.warning("Session directory locked. Killing orphan processes.")
                try:
                    subprocess.run(["taskkill", "/F", "/IM", "msedge.exe"], capture_output=True)
                    subprocess.run(["taskkill", "/F", "/IM", "chrome.exe"], capture_output=True)
                except Exception:
                    pass
                await asyncio.sleep(2)
            else:
                raise e
    
    raise Exception("Failed to launch after 3 retries. Run `force_kill_browser`.")

# ─── Lifecycle Tools ─────────────────────────────────────────────────
@mcp.tool()
async def launch_setup() -> str:
    """
    Launches a VISIBLE browser window for manual login.
    Returns immediately so you can log in at your own pace.
    """
    if state.setup_context:
        return "Setup browser is already open. Please log in, then run `finalize_setup`."
        
    if not state.playwright:
        state.playwright = await async_playwright().start()

    if state.browser_context:
        await state.browser_context.close()
        state.browser_context = None
        state.main_page = None

    try:
        state.setup_context = await state.playwright.chromium.launch_persistent_context(
            user_data_dir=SESSION_DIR,
            headless=False,
            channel="msedge",
            viewport={"width": 1280, "height": 800},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = await state.setup_context.new_page()
        await page.goto("https://www.linkedin.com/login")
        return "VISIBLE browser launched. Log in manually, then run `finalize_setup`."
    except Exception as e:
        if "lock" in str(e).lower() or "ebusy" in str(e).lower():
            return "Error: Profile locked. Run `force_kill_browser` first."
        return f"Error launching setup: {str(e)}"

@mcp.tool()
async def finalize_setup() -> str:
    """
    Finalizes the setup by saving the storage state and booting the background tab.
    Run this ONLY after you have manually logged in via `launch_setup`.
    """
    if not state.setup_context:
        return "Setup context not found. Did you run `launch_setup` first?"
        
    try:
        await state.setup_context.close()
        state.setup_context = None
        await ensure_active_session()
        return "Setup Complete! God-Mode background tab is now active."
    except Exception as e:
         return f"Failed to finalize setup: {str(e)}"

@mcp.tool()
async def force_kill_browser() -> str:
    """Brutally kills any hanging Chrome/Edge processes on the machine. Use for recovery."""
    try:
        subprocess.run(["taskkill", "/F", "/IM", "msedge.exe"], capture_output=True)
        subprocess.run(["taskkill", "/F", "/IM", "chrome.exe"], capture_output=True)
        
        if state.browser_context:
            await state.browser_context.close()
        if state.setup_context:
            await state.setup_context.close()
        if state.playwright:
            await state.playwright.stop()
            
        state.browser_context = None
        state.setup_context = None
        state.playwright = None
        state.main_page = None
        state.resolved_profile_url = None
        
        return "All browser processes killed and state reset."
    except Exception as e:
        return f"Warning during kill: {str(e)}. State reset attempted."

@mcp.tool()
async def get_status() -> str:
    """Quickly checks the health of the connection to LinkedIn."""
    status = []
    status.append(f"Playwright instance: {'ONLINE' if state.playwright else 'OFFLINE'}")
    status.append(f"Visible Setup Context: {'OPEN' if state.setup_context else 'CLOSED'}")
    status.append(f"God-Mode Background Context: {'ACTIVE' if state.browser_context else 'INACTIVE'}")
    
    if state.main_page and not state.main_page.is_closed():
        status.append(f"God-Mode Current URL: {state.main_page.url}")
    else:
         status.append("God-Mode Page: NOT RUNNING")
    
    if state.resolved_profile_url:
        status.append(f"Cached Profile URL: {state.resolved_profile_url}")
         
    return "\n".join(status)

# ─── The Master DOM-Bridge Tool ──────────────────────────────────────
@mcp.tool()
async def control_linkedin(action: str, selector: str = "", text: str = "", timeout: int = 5000) -> str:
    """
    The Master DOM-Bridge Tool. All profile interactions flow through here.
    Actions:
    - 'goto': Navigate to URL in `text`.
    - 'click': Click `selector`. Auto-scrolls to center first to dodge sticky headers.
    - 'force_click': Like click, but hides the sticky nav bar and uses force:true. Use when standard click fails with 'intercepts pointer events'.
    - 'fill': Fill `selector` with `text` (standard inputs).
    - 'press': Press key `text` on `selector` (e.g., 'Escape', 'Enter').
    - 'type': Type text character-by-character into `selector` (crucial for ProseMirror). Timeout auto-scales with text length.
    - 'select_all_and_delete': Clear the `selector` (crucial for ProseMirror).
    - 'wait_for': Wait for `selector`.
    - 'scroll': Scroll down. Waits for body to exist first.
    - 'refresh_page': Reload current page.
    - 'screenshot': Take a screenshot and return the path.
    - 'evaluate_js': Run JS snippet in `text`.
    - 'get_profile_dom': Returns JSON map of top-level sections. Auto-scrolls to load lazy content first.
    - 'get_modal_dom': Returns JSON map of an open modal/dialog. Checks both <dialog> and .artdeco-modal. Filters out ad dialogs.
    - 'get_form_dom': Returns JSON map of all inputs on the current page. Use for full-page edit forms (Experience, Skills).
    """
    try:
        page = await ensure_active_session()
        
        # ── Navigation ──
        if action == "goto":
            await page.goto(text, wait_until="commit")
            return f"Navigated to {text}"
            
        # ── Click (with auto-scroll to center) ──
        # FIX #3: Always scroll element to center before clicking to dodge sticky header
        elif action == "click":
            loc = page.locator(selector).first
            await loc.scroll_into_view_if_needed(timeout=timeout)
            try:
                await loc.click(timeout=timeout)
            except Exception as click_err:
                if "intercepts pointer events" in str(click_err):
                    # Fallback: try JS click
                    await loc.evaluate("el => el.click()")
                    return f"Clicked {selector} (via JS fallback — header was blocking)"
                raise click_err
            return f"Clicked {selector}"
            
        # ── Force Click (hides sticky nav, force: true) ──
        # FIX #3: Nuclear option for when even auto-scroll fails
        elif action == "force_click":
            # Hide the sticky global nav to prevent interception
            await page.evaluate("""
                () => {
                    const nav = document.querySelector('header, nav, .global-nav__content, .scaffold-layout__detail');
                    if (nav) nav.style.display = 'none';
                }
            """)
            await page.wait_for_timeout(200)
            loc = page.locator(selector).first
            await loc.scroll_into_view_if_needed(timeout=timeout)
            await loc.click(force=True, timeout=timeout)
            # Restore the nav
            await page.evaluate("""
                () => {
                    const nav = document.querySelector('header, nav, .global-nav__content');
                    if (nav) nav.style.display = '';
                }
            """)
            return f"Force-clicked {selector}"
            
        elif action == "fill":
            await page.locator(selector).first.fill(text, timeout=timeout)
            return f"Filled {selector} with '{text}'"
            
        elif action == "press":
            await page.locator(selector).first.press(text, timeout=timeout)
            return f"Pressed {text} on {selector}"
            
        # ── Type (auto-scaling timeout) ──
        # FIX #4: Timeout scales with text length. Reduced delay for speed.
        elif action == "type":
            auto_timeout = max(timeout, len(text) * 80)
            await page.locator(selector).first.type(text, delay=20, timeout=auto_timeout)
            return f"Typed {len(text)} chars into {selector} (timeout={auto_timeout}ms)"
            
        elif action == "select_all_and_delete":
            loc = page.locator(selector).first
            await loc.click(timeout=timeout)
            await page.keyboard.press("Control+A")
            await page.keyboard.press("Backspace")
            return f"Cleared contents of {selector}"
            
        elif action == "wait_for":
            await page.locator(selector).first.wait_for(state="visible", timeout=timeout)
            return f"Element '{selector}' is now visible"
            
        # ── Scroll (with body guard) ──
        # FIX #11: Wait for body to exist before scrolling
        elif action == "scroll":
            await page.wait_for_selector("body", timeout=timeout)
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await page.wait_for_timeout(2000)
            return "Scrolled to bottom of page."
            
        elif action == "refresh_page":
            await page.reload(wait_until="commit")
            return "Page reloaded successfully."
            
        # ── Screenshot (dedicated directory) ──
        # FIX #12: Organized screenshot storage
        elif action == "screenshot":
            path = os.path.join(SCREENSHOT_DIR, f"screenshot_{int(time.time())}.png")
            await page.screenshot(path=path)
            return f"Screenshot saved to {path}"
            
        elif action == "evaluate_js":
            result = await page.evaluate(text)
            if isinstance(result, dict) or isinstance(result, list):
                return json.dumps(result, indent=2)
            return str(result)
            
        # ── get_profile_dom (REWRITTEN) ──
        # FIX #2, #8, #9: Auto-scrolls, deep section scan, exact aria-labels
        elif action == "get_profile_dom":
            # Step 1: Scroll to load all lazy sections
            await page.wait_for_selector("body", timeout=5000)
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await page.wait_for_timeout(2500)
            
            js = """
            () => {
                const result = {};
                const sections = document.querySelectorAll('section');
                
                sections.forEach(sec => {
                    // Find the header text
                    const headerEl = sec.querySelector('span[aria-hidden="true"]');
                    const header = headerEl ? headerEl.innerText.trim() : null;
                    if (!header) return;
                    
                    // Find all interactive buttons with aria-labels
                    const buttons = Array.from(sec.querySelectorAll('button[aria-label], a[aria-label]'))
                        .map(b => ({
                            tag: b.tagName.toLowerCase(),
                            label: b.getAttribute('aria-label'),
                            href: b.getAttribute('href') || null
                        }));
                    
                    if (buttons.length > 0) {
                        result[header] = buttons;
                    }
                });
                
                // Also find top-level "Add section" button
                const addSectionBtns = Array.from(document.querySelectorAll('a, button'))
                    .filter(b => b.innerText && b.innerText.trim() === 'Add section');
                if (addSectionBtns.length > 0) {
                    result['__add_section__'] = addSectionBtns.map(b => ({
                        tag: b.tagName.toLowerCase(),
                        label: 'Add section',
                        href: b.getAttribute('href') || null
                    }));
                }
                
                return result;
            }
            """
            result = await page.evaluate(js)
            return json.dumps(result, indent=2)
            
        # ── get_modal_dom (REWRITTEN) ──
        # FIX #1, #5, #7: Checks <dialog> AND .artdeco-modal. Filters ads.
        elif action == "get_modal_dom":
            js = """
            () => {
                // Priority 1: Open <dialog> elements (new LinkedIn)
                const dialogs = Array.from(document.querySelectorAll('dialog[open]'));
                // Filter out ad dialogs
                const profileDialogs = dialogs.filter(d => {
                    const headerText = (d.querySelector('h2') || d.querySelector('h1'))?.innerText || '';
                    return !headerText.toLowerCase().includes('ad') && !headerText.toLowerCase().includes('report');
                });
                
                let container = profileDialogs.length > 0 ? profileDialogs[0] : null;
                
                // Priority 2: Legacy .artdeco-modal
                if (!container) {
                    container = document.querySelector('.artdeco-modal');
                }
                
                if (!container) {
                    return {error: "No modal or dialog found. LinkedIn may use full-page forms — try 'get_form_dom' instead."};
                }
                
                const header = (container.querySelector('h2') || container.querySelector('h1'))?.innerText || 'Unknown';
                const inputs = Array.from(container.querySelectorAll('input, textarea, select, div[role="textbox"]'));
                const buttons = Array.from(container.querySelectorAll('button, a'))
                    .map(b => b.innerText.trim())
                    .filter(t => t.length > 0 && t.length < 50);
                
                return {
                    type: container.tagName.toLowerCase(),
                    header: header,
                    fields: inputs.map(i => ({
                        tag: i.tagName.toLowerCase(),
                        type: i.type || null,
                        id: i.id || null,
                        label: i.getAttribute('aria-label') || i.name || i.placeholder || null
                    })),
                    buttons: buttons
                };
            }
            """
            result = await page.evaluate(js)
            return json.dumps(result, indent=2)
            
        # ── get_form_dom (NEW) ──
        # FIX #6: For full-page edit forms (Experience, Skills) that are NOT modals
        elif action == "get_form_dom":
            js = """
            () => {
                const url = window.location.href;
                const inputs = Array.from(document.querySelectorAll('input, textarea, select, div[role="textbox"]'))
                    .filter(i => {
                        // Skip hidden/ad inputs
                        const rect = i.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                    });
                    
                const saveBtn = Array.from(document.querySelectorAll('button'))
                    .find(b => b.innerText && b.innerText.trim() === 'Save');
                    
                return {
                    url: url,
                    save_button_found: !!saveBtn,
                    fields: inputs.map(i => {
                        // Try to find the associated label
                        const wrapper = i.closest('div');
                        const labelEl = wrapper ? wrapper.querySelector('label') : null;
                        const labelText = labelEl ? labelEl.innerText.trim() : null;
                        
                        return {
                            tag: i.tagName.toLowerCase(),
                            type: i.type || null,
                            id: i.id || null,
                            label: i.getAttribute('aria-label') || labelText || i.name || i.placeholder || null,
                            value: i.value || i.innerText?.substring(0, 50) || null
                        };
                    })
                };
            }
            """
            result = await page.evaluate(js)
            return json.dumps(result, indent=2)
            
        else:
            return f"Unknown action: {action}. Valid: goto, click, force_click, fill, press, type, select_all_and_delete, wait_for, scroll, refresh_page, screenshot, evaluate_js, get_profile_dom, get_modal_dom, get_form_dom"
            
    except Exception as e:
        return f"God-Mode Error ({action}): {str(e)}"

@mcp.tool()
async def get_profile() -> str:
    """
    Reads full profile data via Voyager API (instant, no DOM needed).
    Returns JSON blob of experience, education, skills, intro, etc.
    """
    try:
        page = await ensure_active_session()
        js = """
        async () => {
            const res = await fetch('https://www.linkedin.com/voyager/api/identity/profiles/me/profileView', {
                headers: { 'accept': 'application/vnd.linkedin.normalized+json+2.1' }
            });
            return await res.json();
        }
        """
        result = await page.evaluate(js)
        return json.dumps(result, indent=2)
    except Exception as e:
        return f"Error fetching profile API: {str(e)}"

@mcp.tool()
async def get_analytics_snapshot() -> str:
    """Reads profile impressions and search appearance stats via Voyager API."""
    try:
        page = await ensure_active_session()
        js = """
        async () => {
            const res = await fetch('https://www.linkedin.com/voyager/api/identity/profiles/me/analytics/snapshot', {
                headers: { 'accept': 'application/vnd.linkedin.normalized+json+2.1' }
            });
            return await res.json();
        }
        """
        result = await page.evaluate(js)
        return json.dumps(result, indent=2)
    except Exception as e:
        return f"Error fetching analytics API: {str(e)}"

# ─── High-Level Macro Tools (One-Shot Control) ───────────────────────
@mcp.tool()
async def update_about_section(new_text: str) -> str:
    """
    ONE-SHOT: Navigates to the About section, clicks edit, replaces text, and saves.
    Use this instead of chaining low-level DOM commands.
    """
    try:
        page = await ensure_active_session()
        await page.goto("https://www.linkedin.com/in/me/", wait_until="commit")
        await page.wait_for_timeout(2000)
        
        # Click Edit About
        await page.evaluate("""
            () => {
                const aboutSec = Array.from(document.querySelectorAll('section')).find(s => s.innerText && s.innerText.includes('About'));
                if(aboutSec) {
                    const editBtn = aboutSec.querySelector('button[aria-label*="Edit"], a[aria-label*="Edit"]');
                    if(editBtn) editBtn.click();
                }
            }
        """)
        
        # Wait for form
        loc = page.locator("div[role='textbox'], textarea").first
        await loc.wait_for(state="visible", timeout=10000)
        
        # Clear and Type
        await loc.click()
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        
        # Auto-scale timeout for long text
        auto_timeout = max(10000, len(new_text) * 80)
        await loc.type(new_text, delay=20, timeout=auto_timeout)
        
        # Save
        await page.locator("button:has-text('Save')").first.click()
        return "SUCCESS: About section updated."
    except Exception as e:
        return f"MACRO Error (About): {str(e)}"

@mcp.tool()
async def update_experience_description(company_name: str, new_text: str) -> str:
    """
    ONE-SHOT: Safely navigates to the detailed Experience view, finds the specific job by company name, replaces its description, and saves.
    """
    try:
        page = await ensure_active_session()
        await page.goto("https://www.linkedin.com/in/me/details/experience/", wait_until="commit")
        await page.wait_for_timeout(2500)
        
        # Click Edit for Company
        js_find_edit = f"""
            () => {{
                const entries = Array.from(document.querySelectorAll('.pvs-list__paged-list-item, .pvs-entity'));
                const target = entries.find(e => e.innerText && e.innerText.toLowerCase().includes("{company_name.lower()}"));
                if(target) {{
                    const editBtn = target.querySelector('a[aria-label*="Edit"], button[aria-label*="Edit"]');
                    if(editBtn) {{
                        editBtn.click();
                        return "clicked";
                    }}
                }}
                return "not found";
            }}
        """
        res = await page.evaluate(js_find_edit)
        if res == "not found": return f"Failed to find edit button for '{company_name}'."
        
        # Wait for form
        loc = page.locator("div[role='textbox']").first
        await loc.wait_for(state="visible", timeout=10000)
        
        # Clear and Type
        await loc.click()
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        
        auto_timeout = max(10000, len(new_text) * 80)
        await loc.type(new_text, delay=20, timeout=auto_timeout)
        
        # Save
        await page.locator("button:has-text('Save')").first.click()
        return f"SUCCESS: Experience description updated for '{company_name}'."
    except Exception as e:
        return f"MACRO Error (Exp Desc): {str(e)}"

@mcp.tool()
async def add_skills_to_experience(company_name: str, skills: list[str]) -> str:
    """
    ONE-SHOT: Opens the Experience edit form for `company_name` and uses complex React synthetic events to inject technical skills via the '+ Add skill' button.
    This handles LinkedIn's strict autocomplete dictionary requirements.
    """
    try:
        page = await ensure_active_session()
        await page.goto("https://www.linkedin.com/in/me/details/experience/", wait_until="commit")
        await page.wait_for_timeout(2500)
        
        # Click Edit for Company
        js_find_edit = f"""
            () => {{
                const entries = Array.from(document.querySelectorAll('.pvs-list__paged-list-item, .pvs-entity'));
                const target = entries.find(e => e.innerText && e.innerText.toLowerCase().includes("{company_name.lower()}"));
                if(target) {{
                    const editBtn = target.querySelector('a[aria-label*="Edit"], button[aria-label*="Edit"]');
                    if(editBtn) {{ editBtn.click(); return "clicked"; }}
                }}
                return "not found";
            }}
        """
        if await page.evaluate(js_find_edit) == "not found": 
            return f"Failed to find edit button for '{company_name}'."
        
        # Wait for form to open
        await page.locator("button:has-text('Save')").first.wait_for(state="visible", timeout=10000)
        
        results = []
        for skill in skills:
            js_add_skill = f"""
                async () => {{
                    const btn = Array.from(document.querySelectorAll('button')).find(b => b.innerText && b.innerText.includes('Add skill') && !b.innerText.includes('Media'));
                    if (!btn) return "Add skill button not found";
                    btn.click();
                    
                    await new Promise(r => setTimeout(r, 800));
                    const input = Array.from(document.querySelectorAll('input')).find(i => i.placeholder && i.placeholder.includes('Skill (ex:'));
                    if (!input) return "Input not found";
                    
                    input.focus();
                    input.click();
                    const nativeInputValueSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                    nativeInputValueSetter.call(input, "{skill}");
                    input.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    
                    await new Promise(r => setTimeout(r, 1500));
                    
                    const options = Array.from(document.querySelectorAll('[role="option"], li.artdeco-typeahead__result'));
                    const target = options.find(o => o.innerText.toLowerCase().trim() === "{skill}".toLowerCase()) 
                                || options.find(o => o.innerText.toLowerCase().includes("{skill}".toLowerCase()))
                                || options[0];
                                
                    if (target) {{
                        target.scrollIntoView({{block: 'center'}});
                        target.click();
                        await new Promise(r => setTimeout(r, 800));
                        return "Added " + target.innerText.trim();
                    }}
                    return "No dropdown matched for {skill}";
                }}
            """
            res = await page.evaluate(js_add_skill)
            results.append(res)
            
        # Save
        await page.locator("button:has-text('Save')").first.click()
        await page.wait_for_timeout(1500)
        return f"SUCCESS: Added skills to '{company_name}'. Details: {results}"
    except Exception as e:
        return f"MACRO Error (Add Skills): {str(e)}"

@mcp.tool()
async def update_intro(
    first_name: str = None, 
    last_name: str = None, 
    headline: str = None, 
    industry: str = None,
    pronouns: str = None
) -> str:
    """
    ONE-SHOT: Updates the basic intro section (Name, Headline, Industry, Pronouns) in one go.
    Navigates to profile, opens 'Edit profile' modal, and maps fields based on labels.
    """
    try:
        page = await ensure_active_session()
        await page.goto("https://www.linkedin.com/in/me/", wait_until="commit")
        await page.wait_for_timeout(2500)
        
        # 1. Open Modal
        await page.click('a[aria-label="Edit profile"]')
        await page.wait_for_selector('.artdeco-modal, dialog', timeout=10000)
        await page.wait_for_timeout(1000)

        results = []

        # Helper to find and update via label
        async def update_field(label_text, value, is_autocomplete=False):
            if not value: return None
            
            # Find the field using a complex label-to-input mapping
            selector = f"""
                () => {{
                    const root = document.querySelector('.artdeco-modal__content, dialog');
                    if (!root) return null;
                    const elements = Array.from(root.querySelectorAll('p, label, div'));
                    const label = elements.find(el => el.innerText && el.innerText.trim().startsWith('{label_text}'));
                    if (!label) return "Label not found";
                    
                    const container = label.closest('div._0d26244a, .fb-single-line-text, .fb-multi-line-text, .artdeco-text-input');
                    const field = (container || label.parentElement).querySelector('input, textarea, [role="textbox"], select');
                    if (!field) return "Field not found near label";
                    
                    field.scrollIntoView({{block: 'center'}});
                    field.focus();
                    return field.id || "no-id";
                }}
            """
            field_id = await page.evaluate(selector)
            if not field_id or "not found" in str(field_id):
                return f"Failed to find field for '{label_text}'"

            # Use different typing logic based on element type
            if is_autocomplete:
                # Industry/Company typeahead logic
                await page.fill(f'#{field_id.replace(":", "\\\\:")}' if field_id != "no-id" else 'input[placeholder=""]', "")
                await page.keyboard.type(value)
                await page.wait_for_timeout(2000)
                # Click first option
                await page.evaluate("""
                    () => {
                        const opt = document.querySelector('[role="option"], .artdeco-typeahead__result');
                        if (opt) opt.click();
                    }
                """)
                return f"Updated {label_text} with autocomplete"
            else:
                # Standard input/textbox
                # Headline is often role="textbox" contenteditable
                is_textbox = await page.evaluate(f'document.getElementById("{field_id}").getAttribute("role") === "textbox"')
                
                await page.keyboard.press("Control+A")
                await page.keyboard.press("Backspace")
                await page.keyboard.type(value)
                return f"Updated {label_text}"

        # Execute updates
        if first_name: results.append(await update_field("First name", first_name))
        if last_name: results.append(await update_field("Last name", last_name))
        if headline: results.append(await update_field("Headline", headline))
        if industry: results.append(await update_field("Industry", industry, is_autocomplete=True))
        
        # Final Save
        await page.click('button:has-text("Save")')
        await page.wait_for_timeout(2000)
        
        return f"SUCCESS: Intro updated. Details: {results}"
    except Exception as e:
        return f"MACRO Error (Update Intro): {str(e)}"

@mcp.tool()
async def update_headline(new_headline: str) -> str:
    """
    ONE-SHOT: Safely navigates to the profile, clicks the top intro Edit button, updates the Headline, and saves.
    """
    try:
        page = await ensure_active_session()
        await page.goto("https://www.linkedin.com/in/me/", wait_until="commit")
        await page.wait_for_timeout(2500)
        
        # Click Top Intro Edit (usually the first edit button on the page directly under the banner)
        js_find_edit = """
            () => {
                const introSec = document.querySelector('.ph5'); // The main profile intro card
                if (introSec) {
                    const editBtn = introSec.querySelector('button[aria-label*="Edit intro"], a[aria-label*="Edit"]');
                    if (editBtn) { editBtn.click(); return "clicked"; }
                }
                // Fallback: click the first edit button on the page
                const anyEdit = document.querySelector('button[aria-label*="Edit intro"], button[aria-label*="Edit profile"]');
                if (anyEdit) { anyEdit.click(); return "clicked"; }
                return "not found";
            }
        """
        if await page.evaluate(js_find_edit) == "not found":
            return "Failed to find the Intro/Headline edit button."
            
        # Wait for form
        await page.locator("button:has-text('Save')").first.wait_for(state="visible", timeout=10000)
        await page.wait_for_timeout(1500)
        
        # We need to find the specific Headline input
        js_find_headline_input = """
            () => {
                const inputs = Array.from(document.querySelectorAll('input, textarea'));
                const headlineInput = inputs.find(i => 
                    (i.id && i.id.toLowerCase().includes('headline')) ||
                    (i.name && i.name.toLowerCase().includes('headline')) ||
                    (i.getAttribute('aria-label') && i.getAttribute('aria-label').toLowerCase().includes('headline'))
                );
                if (headlineInput) {
                    headlineInput.focus();
                    headlineInput.click();
                    return "found";
                }
                return "not found";
            }
        """
        if await page.evaluate(js_find_headline_input) == "not found":
            # Fallback if specific headline isn't found - we must abort safely
            await page.locator("button[aria-label='Dismiss']").first.click()
            return "Failed to find Headline input field inside modal."
            
        # Clear and Type into focused element
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        
        # Type the new headline
        await page.keyboard.type(new_headline, delay=30)
        
        # Save
        await page.locator("button:has-text('Save')").first.click()
        await page.wait_for_timeout(1500)
        return "SUCCESS: Headline updated."
    except Exception as e:
        return f"MACRO Error (Headline): {str(e)}"

@mcp.tool()
async def add_profile_skills(skills: list[str]) -> str:
    """
    ONE-SHOT: Navigates to the main Skills section, opens the generic adding form, and uses React events to inject multiple skills to the profile.
    """
    try:
        page = await ensure_active_session()
        await page.goto("https://www.linkedin.com/in/me/details/skills/", wait_until="commit")
        await page.wait_for_timeout(2500)
        
        # Click Add skill button on the skills list page
        js_find_add = """
            () => {
                const btn = Array.from(document.querySelectorAll('a, button')).find(b => b.innerText && b.innerText.includes('Add skill'));
                if (btn) { btn.click(); return "clicked"; }
                return "not found";
            }
        """
        if await page.evaluate(js_find_add) == "not found":
            return "Failed to find the main '+ Add skill' button on the Skills page."
            
        # Wait for form
        await page.locator("button:has-text('Save')").first.wait_for(state="visible", timeout=10000)
        
        results = []
        for skill in skills:
            js_add_skill = f"""
                async () => {{
                    const input = Array.from(document.querySelectorAll('input')).find(i => i.placeholder && i.placeholder.includes('Skill (ex:'));
                    if (!input) return "Input not found";
                    
                    input.focus();
                    input.click();
                    const nativeInputValueSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                    nativeInputValueSetter.call(input, "{skill}");
                    input.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    
                    await new Promise(r => setTimeout(r, 1500));
                    
                    const options = Array.from(document.querySelectorAll('[role="option"], li.artdeco-typeahead__result'));
                    const target = options.find(o => o.innerText.toLowerCase().trim() === "{skill}".toLowerCase()) 
                                || options.find(o => o.innerText.toLowerCase().includes("{skill}".toLowerCase()))
                                || options[0];
                                
                    if (target) {{
                        target.scrollIntoView({{block: 'center'}});
                        target.click();
                        await new Promise(r => setTimeout(r, 800));
                        return "Added " + target.innerText.trim();
                    }}
                    return "No dropdown matched for {skill}";
                }}
            """
            res = await page.evaluate(js_add_skill)
            results.append(res)
            
            # Since this is a generic form, we might need to clear the input for the next skill if it didn't create a pill
            # But normally LinkedIn clears it when a pill is created. 
            
        # Save
        await page.locator("button:has-text('Save')").first.click()
        await page.wait_for_timeout(1500)
        return f"SUCCESS: Added main profile skills. Details: {results}"
    except Exception as e:
        return f"MACRO Error (Add Profile Skills): {str(e)}"

if __name__ == "__main__":
    logging.info("Starting LinkedIn God-Mode MCP server...")
    mcp.run(transport='stdio')
