# App UI changes

A running log of changes to the web app's look and layout (`App/`), so they can be explained and committed together.
Nothing here changes the pipeline or how parsing works.

## 1. New theme (2026-12-08)

**Why:** the old pink/green gradient looked dated and its styles were mixed into `main.py`.

**What changed**

| Area | Before | After |
|---|---|---|
| Colours | Pink/green gradient, pink buttons | Light grey background, white cards, indigo accent (`#4f46e5`) |
| Dark mode | None | Automatic, follows the system setting (`prefers-color-scheme`) |
| Where the styles live | A `<style>` block inside `main.py` + a small `style.css` | Everything in `App/static/style.css`, driven by CSS variables at the top of the file |
| Header | "Google Drive folder check" title in a card | Sticky top bar: logo, app name, Drive path, email, Refresh, Sign out |
| Signed-out page | Grey text + a button | Centred welcome card with a "Sign in with Google" button |
| Status messages | Coloured text | Small banners (green = found, red = problem, grey = neutral) |
| Report cards | Pink borders, plain rows | Neutral cards, rows highlight on hover, status labels with a coloured dot |
| Pop-ups and progress bar | Pink | Same behaviour, new colours |
| App icon | Pink/green "AB" | White "AB" on an indigo gradient (`icon-192.png`, `icon-512.png`); old ones were backed up outside the repo |
| Browser/PWA colour | Pink | White (light) / near-black (dark), in `main.py` and `manifest.webmanifest` |

**Code notes**
- `status(text, kind)` in `main.py` now takes a style name. `GREEN`, `RED` and `GREY` are kept as the names `"ok"`, `"err"` and `"muted"`, so existing calls didn't change.
- `page(body, actions="", chat=False)`: `actions` is the HTML for the top-bar buttons; `chat=True` adds the chat panel.
- `app.js` (click to parse, progress, stop) was not changed: the class names it uses (`.doc`, `.job`, `.fill`, `.joblabel`, `#dlg`) were kept.

## 2. Chat panel (2026-12-08)

**Why:** a place for the future "ask the board assistant" feature.

- The screen is ready; the assistant itself isn't connected. Every message gets a fixed "not connected yet" reply.
- Files: the panel's HTML is `CHAT` in `main.py`, its behaviour is `App/static/chat.js`, its styles are under `/* chat */` in `style.css`.
- Enter sends, Shift+Enter adds a new line, and the input grows as you type.
- **To connect it later:** replace `reply(text)` in `chat.js` with a `fetch` to a new API route in `main.py`. Nothing is stored or sent yet.

## 3. Chat as the main screen, left navbar (2026-12-08)

**Why:** the chat is going to be the main thing people use; the reports list becomes one page of the app.

| Route | Before | After |
|---|---|---|
| `/` | Reports list + a chat panel on the side | **Chat**, full page (signed out: the welcome card) |
| `/documents` | (none) | **Documents**: the reports list, with a Refresh button |

- **Left navbar** (`sidenav()` in `main.py`): logo, Chat, Documents; your email and Sign out at the bottom. On phones it
  turns into a bottom tab bar. To add a page, add a line to `NAV_ITEMS`.
- The top bar and the floating chat panel from step 2 were removed; their styles are gone from `style.css`.
- **Chat page** (`CHAT_PAGE` in `main.py`, `static/chat.js`): an empty state with three suggested questions that send
  when clicked, the message list, and an input pinned at the bottom. Still placeholder replies only.
- `page(body, title=, active=, email=, scripts=)`: with `email` you get the signed-in layout with the navbar;
  without it (sign-in and error pages) a plain centred page. The browser tab title is now "Chat · AI Board Member", etc.
- After sign-in you land on `/` (the chat), as before.
- **Bug fixed:** in step 1 the Drive status line overwrote the page heading (`shown = ...` instead of `shown += ...`).

## 4. Documents page: design options

Five mockups of the Documents page were made to choose from (Claude design canvas "Documents page mockups"):
A table, B company cards, C split view (companies list + details), D year-coverage grid, E status board.
**B was picked** and built (next section).

## 5. Documents page: company cards (option B, 2026-12-08)

- One card per company: a two-letter tile, the name, and `ticker · framework · country` read from the company's
  pipeline `config.json` (via `pipeline.company_status()`), or "No formatter set up yet" / "No PDF reports in this
  folder yet".
- A progress bar: "N of M parsed". Its colour says the state: green = all parsed, amber = something partly parsed
  ("needs attention"), indigo = in progress / not parsed yet, grey = no reports.
- One **tile per report**, labelled with the year from its name (the full name shows on hover). Clicking a tile works
  exactly like clicking a report row before: parse / stop pop-ups, progress. While it runs the tile turns indigo and
  says "Parsing 42%"; the full progress text (and any error) is in the tile's tooltip.
- Partly parsed reports get a line under the tiles listing the missing files.
- The page header shows "4 companies · 4 reports · 2 parsed". **Add company** and the dashed **Add a company** card
  open the Company Reports folder in Drive (adding a company = making its folder there); a company with no PDF gets an
  **Open folder** button.
- The green "Found: Company Reports" banner is gone; problems (folder not found, Drive errors) still show as red banners.
- Code: `render_cards()`, `_company_card()`, `_company_meta()`, `library_summary()` in `main.py`; `CompanyCard` gained
  `folder_id` in `library.py`; `app.js` only changed the progress text; styles under "companies (Documents page)" in
  `style.css`.
- The green status colour was darkened a little (`#15803d` -> `#157a3b`) so green text on the pale green background
  passes the 4.5:1 contrast rule.

## 6. Colour themes: options

Six themes were added to the same design canvas, each shown on the option B page with a small chat preview:
0 Indigo, 1 Slate and teal, 2 Boardroom navy and gold, 3 Warm paper (serif headings), 4 Midnight (dark),
5 Graphite mono. **Warm paper was picked** (next section).

## 7. Warm paper theme, Settings page, collapsible navbar (2026-12-08)

**Theme ("Warm paper")**
- Light: cream background (`#f7f3ec`), off-white cards, a beige navbar, near-black ink, and a terracotta accent
  (`#a6491f`) for buttons and the selected page. Your chat messages are dark ink bubbles.
- Headings use the serif font **Fraunces**; body text stays **Inter**. Both load from Google Fonts (without internet
  the app falls back to Georgia / the system font).
- Dark: a warm dark version (dark brown background, light terracotta accent) instead of the old blue-grey one.
- Every text colour was checked against its background for the 4.5:1 contrast rule, in light and dark.
- New icon: cream "AB" on dark ink. Install colours in `manifest.webmanifest` and the page's `theme-color` match.
- All of this is the colour variables at the top of `style.css`; the dark values are written twice there (once for
  "follow the system", once for "Dark" picked in Settings).

**Settings** (`/settings`, button at the bottom left of the navbar)
- Appearance: Theme (System / Light / Dark) and Navigation bar (Expanded / Collapsed). These are saved in the browser
  (localStorage), not on the server, so each computer/browser keeps its own.
- Account: who is signed in, **Sign out** (moved here from the navbar), and Drive access: "read only" shows an
  **Allow saving** button that asks Google for permission to save parsed files.
- About: the pipeline folder the app uses.

**Collapsible navbar**
- The arrow next to the app name collapses the bar to icons only (72 px); click again to expand. Hovering an icon shows
  its name. The choice is remembered.
- On phones the bar is still the bottom tab bar (now Chat, Documents, Settings); collapsing doesn't apply there.

**Code notes**
- `HEAD_JS` in `main.py` applies the saved theme and navbar state in `<head>`, before the page draws, so there is no
  flash of the wrong theme. `static/ui.js` (new, on every page) wires the arrow button and the Settings switches.
- `sidenav()` now builds links with `_navlink()`; `settings_body()` + the `/settings` route are new.

## How it was checked

The signed-in pages need Google Drive, so they were checked with a small preview script that renders the real pages
with made-up report cards. Checked in light and dark mode, at desktop and phone widths, including the parse pop-up,
progress bar, chat suggestions and the bottom tab bar. Not yet checked while signed in to Drive.

## Files touched

`App/main.py`, `App/library.py`, `App/static/style.css`, `App/static/app.js`, `App/static/chat.js` (new), `App/static/ui.js` (new), `App/static/manifest.webmanifest`,
`App/static/icon-192.png`, `App/static/icon-512.png`, `docs/ui-changes.md` (this file).
