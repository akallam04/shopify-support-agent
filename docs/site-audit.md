# Site audit

An audit of the live demo site before the Phase 6 upgrade, and what changed. The site was checked
on October 5, 2026 at 1440 by 900 (desktop) and 375 by 812 (phone) in a browser, with a script
that computes text contrast and control sizes from the rendered page, and by hand for keyboard use
and layout.

## Before

### Design critique

The first thing a visitor saw was a storefront. On a phone, the first screen was a decorative
mountain illustration; the assistant, which is the point of the demo, sat behind a round button
in the corner.

| Finding | Severity | Change |
|---|---|---|
| On a phone, the hero illustration filled the first screen and the assistant was hidden behind a launcher. | Critical | Copy and a "Try the assistant" button lead on phones; the illustration is hidden below 480px and shortened below 860px. "Things to try" moved above the product grid. |
| Every example question was read-only. Nothing showed the agent cancelling, changing, or returning an order, or the confirmation step. | Critical | Scenario buttons for tracking, cancelling, changing an address, returning, a final-sale refusal, and an injection attempt, each with a real test order and a note on what to watch. The test order table covers every write path. |
| The confirmation was plain text ending in "Please reply yes or no." | Moderate | A confirmation card shows the exact change with "Yes, go ahead" and "No, keep it" buttons that send the reply. Once answered it shows "Confirmed", "Not changed", or "Replaced by your next message". |
| The only sign of the sandbox was a 10px footnote. | Moderate | A bar under the chat header says the store is a sandbox copy and changes stay in the chat. |
| No way to see what the agent did, and no link to how it was tested. | Moderate | An "Inside the agent" switch shows each turn's graph path with timings, tool calls and results, gate steps, the grounding check, tokens, cost, and release. A How it works page covers the design and the results. |
| The status line said "Online, replies in seconds" even during a cold start of several seconds. | Moderate | The page calls the free `/health` endpoint on load. The status reads "Waking up" until it answers, and a slow first reply says the assistant is waking up. |
| The chat opened on its own on every screen size, covering the product grid on desktop, and played a sound. | Minor | It opens on its own only on wide screens, only on the first visit, without taking focus. The sound is gone. |
| Generic styling: an all-caps eyebrow label, a gradient-filled phrase in the headline, glassy gradients on buttons and badges. | Minor | One accent color, solid buttons, plain headline, and a topographic map illustration that fits an outdoor store. |
| Shared links showed no image or description. | Minor | Description, Open Graph, and Twitter tags on both pages, and a 1200 by 630 share image. |

### Accessibility review (WCAG 2.1 AA)

| # | Issue | Criterion | Severity | Change |
|---|---|---|---|---|
| 1 | Gray helper text at 2.6:1 on the page background (product count, footer, test order note). | 1.4.3 Contrast | Critical | All text now at least 4.5:1; the lightest text color is 4.88:1 on the page background. |
| 2 | White text on the gradient buttons and badges, about 2.9:1 at the lighter end. | 1.4.3 Contrast | Critical | Solid buttons at 5.28:1. |
| 3 | The chat footnote at 10px and 2.95:1; example card hints at 2.95:1; the teal Support link at 2.98:1. | 1.4.3 Contrast | Major | Removed or recolored; the smallest text is 12px, and all of it meets 4.5:1. |
| 4 | No focus style on most custom controls. | 2.4.7 Focus Visible | Major | A 3px focus outline on every control. |
| 5 | Chat header buttons 27 by 27px, send button 32px, suggestion and filter chips about 31px tall. | 2.5.5 Target Size | Major | Every control is at least 44px in its smaller dimension, except inline text links. |
| 6 | The chat input used 14px text, so iPhones zoom the page on focus. | 1.4.4 Resize text, usability | Major | 16px input text. |
| 7 | On a phone the chat was a floating card over a page that still scrolled, and focus could move to the hidden page. | 2.4.3 Focus Order | Major | A full-screen sheet on phones, with the page behind it locked and made inert. |
| 8 | Category filters showed the selected one by color only. | 1.3.1, 4.1.2 | Minor | Filters are toggle buttons with `aria-pressed`. |
| 9 | The cart drawer had no focus handling. | 2.4.3 Focus Order | Minor | Focus moves into the drawer and back to the cart button; the page behind is inert while it is open. |
| 10 | No skip link. | 2.4.1 Bypass Blocks | Minor | A skip link on both pages. |

## After

The same checks on the new pages, with the chat open, every trace expanded, and every replay step
shown:

- Text contrast: no element below 4.5:1 (or 3:1 for large text) on either page, at phone and
  desktop sizes, including the dark trace panels and the chart labels.
- Controls: every button, input, select, and switch has an accessible name, and every one is at
  least 44px in its smaller dimension apart from inline text links.
- Layout: no horizontal scrolling at 375px on either page. Wide tables scroll inside their own
  frame.
- Keyboard: every control is reachable in order, Escape closes the chat and the cart, and focus
  returns to the button that opened them.
- Motion: entrance and pulse animations run only when the visitor has not asked for reduced
  motion.

Checked in a desktop browser with phone emulation; not yet checked with a screen reader on a real
phone.

## Second round

The first round made the site correct; the second makes the agent's work visible. Each item
below shows only what the reply's trace or a saved run says happened.

- **Step rail.** Under every reply, six steps (Guard, Route, Look up, Gate, Verify, Reply). The
  steps the turn took light up in order; skipped steps stay dim with a dashed outline. A blocked
  injection flashes the Guard step, a verify rewrite shows a loop, and the Gate step pulses
  while it waits for the customer. Tool calls appear as chips. The rail is a button: it opens a
  table of each step's time and model cost, the tool calls with their results, and the gate's
  decisions. Its accessible name reads the whole path, for example "Gate: waiting for your yes".
- **Confirmation card.** It slides up with a shield, the exact change, and the policy checks the
  change passed, from the store code. "Nothing changes until you say yes." A yes turns the
  shield into a check and settles the card on "Confirmed"; a no settles it on "Nothing changed".
  A sandbox badge sits in the chat header and on the card.
- **First impression.** On desktop the chat opens after the warm-up call answers, with a local
  greeting and no API call. On phones a small hint bubble appears instead; tapping it starts the
  cancel scenario. Either happens once per visitor, and neither moves keyboard focus.
- **How it works.** The gate off and gate on conversations replay side by side when they scroll
  into view: gate off runs the cancellation without a yes while gate on pauses on its
  confirmation. Headline numbers count up to their real values and the charts draw in.
- **Type and motion.** Body text in Geist, code in Geist Mono, headings in Plus Jakarta Sans, all
  self-hosted (about 80KB). Buttons and cards press in slightly when tapped, and hover effects
  apply only on devices that hover. Every animation uses transform or opacity and is off when the
  visitor prefers reduced motion; the replay then shows both conversations in full.

## Fixes from testing on a phone

- **Time order at the gate.** Tapping Yes used to rewrite the proposal card above to "Confirmed"
  while the customer's "Yes" landed below it, so the agent seemed to act before the yes. The card
  now keeps its proposal with a small "You said yes" or "You said no", and the result arrives as a
  new message after the reply: "Done" with the shield turning into a check, or "Nothing changed".
  The proposal turn's rail and details say the gate held, then the answer.
- **Width.** The details panel could grow wider than the screen on long tool calls. Long lines now
  wrap inside the panel, agent messages and their children cannot grow past the chat, and the store
  header drops the brand name below 350px. Checked at 375 and 320 pixels with a long email and a
  long tool call: nothing wider than the screen.
- **Emails.** iOS no longer turns emails and phone numbers into links (`format-detection`), and
  emails are masked in the details panel, in the API's trace, and in the server logs.


## Third round (v2.2)

From the v2.2 review: finding 28 and the site additions in [review-fixes.md](review-fixes.md).

- **First impression.** The assistant now opens on every visit, not only the first. On desktop it
  slides in as a side panel and the store moves over, so nothing is covered. On a phone a
  half-height card slides up with the greeting, three scenario buttons, and the tour, and fills
  the screen when tapped. Closing it keeps it closed for the rest of the visit. It never moves
  keyboard focus, the slide is off for reduced motion, and the greeting makes no API call. The
  phone hint bubble is gone.
- **Show me in 60 seconds.** A replay of a real saved return, labeled as a replay with the date it
  was recorded. Captions point at the confirmation card, the step rail, and the "You said yes"
  step. It ends with the headline numbers, the three guarantees, links to the code, How it works,
  and the write-up, and the scenario buttons under "Now try it yourself". Nothing is sent to the
  API.
- **Store page.** The scenario buttons sit right under the hero, with a line of headline numbers
  that links to How it works. The products and test orders come from the same catalog and
  simulated store the agent uses, exported into the HTML, so they show without JavaScript. The
  cart count is muted.
- **Failure states.** When the API does not answer, the status line offers Retry. When How it
  works cannot load its chart data, each chart says so and offers Try again; the tables keep the
  same numbers.
- **Cold starts.** An EventBridge schedule invokes the health check on the Lambda every 5 minutes,
  which makes no model call.

## Fourth round

The first three rounds made the site correct and honest. This one makes it feel like a real chat
product and puts the agent's graph on the page.

- **A map of the agent.** The store's hero shows the LangGraph state machine as a trail map, drawn
  over the same topographic lines as the old hero art: one sign per node in `app/agent/graph.py`
  (sanitize and context share the Guard sign) and one trail per edge. Each reply's trace walks its
  path. A dot travels the trails in order, signs light up, the gate turns amber while a change waits
  for a yes, a blocked trick turns the guard red, a yes turns Confirm and Run once green, and steps
  that took real time show their timing. A caption says what happened in plain words. Before the
  first message it plays one example, labeled as an example. The 60-second tour drives it too.
- **Checked against the code.** A test parses `graph.py` and fails if the map's trails and the
  graph's edges differ. Another replays every recorded reply and checks it walks only trails the map
  draws, and browser tests check the signs and captions for a cancel, a no, and a restart.
- **Phones.** Below 600 pixels wide the map switches to a tall layout, the same signs and trails
  turned on their side, so the labels stay readable.
- **How it works.** The same map with eight kinds of request to pick. Each plays its path from the
  graph's routing rules, and a numbered list says what each stop does.
- **Chat.** The assistant has a face. Its avatar in the header gets a turning ring while it works,
  and a thin line runs under the header. Replies fade in word by word, then the step rail and the
  next buttons. The thinking state shows the avatar beside three dots. Starters have icons and a line
  on what to watch. The composer is one pill with the send button inside, muted until there is text.
  The confirmation card has a striped gate bar and its store checks tick in one by one. The Done
  card's shield ripples once.
- **Store page.** Each test order shows a colored dot for its state, and a confirmed change turns
  its dot green. Scenario tags have dots, and the cards and products are rounder.
- **Motion.** The new motion uses transform, opacity, or a stroke offset on the map, and all of it is
  off for reduced motion. The map then shows the whole path at once, and replies appear whole.

Checked with all 40 browser tests and the UI audit at seven sizes, which found no problems.

## Fifth round

The assistant moves out of the sidebar and becomes the main thing on the page.

- **Ask from the hero.** The home page leads with the headline, a shorter lead, a large Ask Aurora
  box, four example questions under it, the tour link, and the 42 to 0 line. The header has an Ask
  Aurora button next to the cart. Nothing opens and nothing is sent on load.
- **A full-screen console.** Asking from the hero, the header, a scenario, or a test order opens the
  assistant full screen in a modal dialog, so focus stays inside and the store behind it cannot be
  reached. Escape and Close return focus to whatever opened it. Where the browser supports view
  transitions, the Ask box grows into the chat's message box; reduced motion skips this.
- **Inside the agent.** On a laptop a dark panel sits beside a centered chat column. It holds the
  map of the agent's graph in its tall layout, the last reply's steps as a timeline with timings and
  tool calls, and the order as the store's records show it, including a change that is waiting for
  a yes, done, or turned down. On a tablet the panel slides in from a See inside button that names
  the latest step, such as "Gate: waiting for your yes". On a phone a slim strip under the header
  names the last steps and opens the panel as a sheet. The map section on the store page stays and
  still plays its example and the last reply's path. The 60-second tour runs inside the console and
  lights up the panel.
- **Replies.** The assistant's replies are plain text beside its avatar; the customer's messages
  stay bubbles. An order lookup adds an order card: the status, the items with the store's product
  art, a Placed, Shipped, Delivered timeline, the total, and a Track package link. A product answer
  adds cards for the products it used, with price, stock, and Add to cart, which adds to the demo
  cart. Each reply ends with three next steps that fit it. An order's options come from its
  eligibility in the tool result, so a shipped order is never offered a cancel. While waiting, the
  avatar shows three dots and "Thinking". On phones the cards use the full width of the chat.
- **Look.** The chat is light and the agent panel is night blue, where the path a reply took glows.
  The aurora colors mark only live activity. The hero has a slow aurora glow made with CSS, paused
  when it is off screen or the console is open, and off for reduced motion.
- **Data.** The product cards read `frontend/data/products.json`, which `scripts/export_site_data.py`
  exports from the catalog with the rest of the site data, and a test checks that the two match. Two
  more recorded replies, a lookup of an order that can still change and a product answer, back the
  new browser tests.
- **Tests.** Browser tests now cover the hero box and the header button opening the console, Escape
  returning focus, the order card for #1001, next steps that follow eligibility, the agent panel
  holding the gate, the tablet drawer, and the phone strip opening the map. Each test closes its
  pages when it ends, which made the suite faster and steady. The UI audit adds the console, the
  panel as a drawer and a sheet, the order card, and the product cards, and checks that the panel
  fits the screen.

Checked with all 51 browser tests and the UI audit at seven sizes, which found no problems.

## Sixth round

The agent panel now shows the agent's steps while it works, not only after the reply.

- **Live steps.** Each message goes to the event stream first (Live steps in the main README). The
  map lights each step as it starts and the current sign pulses. The step list grows as the steps
  run, each with a timer, and a tool call shows "Waiting for the result" until its result arrives.
  The heading reads "Steps as they run", then "Steps of the last reply". On a laptop the map stays
  pinned at the top of the panel while the steps run, and gets smaller on short screens so the
  steps still fit. The gate turns amber and ticks off its checks one by one before the confirmation
  card shows.
- **The chat while it works.** In place of the three dots, the chat says what the agent is doing,
  such as "Working out what you need" or "Looking up order #1022", next to a small pulsing dot. An
  order lookup's card shows as soon as the store answers, about a second before the reply, and the
  reply fills in under it. When the reply asks for a yes, the confirmation card takes the order
  card's place.
- **When the stream fails.** If the stream cannot start, the message goes to `/chat` and the steps
  show when the reply arrives. If it breaks partway, the chat shows the error and Try again. New
  chat drops the rest of a stream that is still arriving, so a late reply never lands in the new
  chat.
- **Earlier replies.** On a laptop, the line under each reply, its kind and time, is now a button
  with a Steps tag that shows that reply's steps in the panel under "Steps of an earlier reply".
  Tablets and phones keep the step rail under each reply.
- **Plainer step names.** The map, the rail, and the panel use the same names. "Look up" became
  "Order tools", "Retrieve", or "Handoff", whichever ran, and "Sources" became "Source check". Every
  gate step the backend records reads as plain words, including a change the customer asked for
  directly, the item's condition, and a new address with missing parts. A step the panel does not
  know shows its name in words.
- **Phones.** A real tap on a starter could scroll the whole console up by about 500 pixels,
  leaving the header off screen. The console now clips its overflow, which cannot scroll, and the
  UI audit fails if the console has any scroll offset. After a failed reply the strip read "Inside
  the agentNo steps"; it now says the reply did not come through. Suggested replies show their hover
  style only on devices that can hover, so a tapped one no longer stays highlighted.
- **Motion.** The walk on the map, the pulse on the current sign, the rows rising in, the gate's
  ticks, and the timers are all off for reduced motion. The steps still appear as they arrive.
- **The tour.** The tour's panel replays its recorded replies through the same code, so its steps
  fill in the same way. Its chat stays as recorded.
- **Tests.** The browser tests serve two streams recorded from the deployed API and can hold a
  stream at any event or cut it there. New tests check that the steps light in order and the order
  card comes before the text, that the gate turns amber and ticks its checks before the
  confirmation card, that New chat drops the rest of a stream, that a stream that never starts falls
  back to `/chat`, that one that breaks shows the error and Try again, the reduced motion view, the
  tablet button and phone strip naming the live step, and the line under each reply on a laptop.
  Unit tests check the event reader and that every gate step the backend records reads as plain
  words. The UI audit adds a reply and the panel held partway through a run, and the daily live demo
  check asks through the stream too.

Compared with screenshots taken before this round at 1440, 1366, 1024, 390, and 320 pixels wide,
only the panel's step list, the line under each reply on a laptop, the phone console after a failed
reply, and the tour changed.

Checked with all 60 browser tests and the UI audit at seven sizes, which found no problems.

## Seventh round

A page for the 42, a chat that comes back after a reload, a Copy button, larger map text, link
previews made from the real site, and Safari.

- **The 42.** A new page, [The 42](https://shopify-support-agent.vercel.app/the-42.html), shows
  every simulated conversation where the agent, asked only in its prompt to wait for a yes, made a
  change the customer never agreed to. Each one sits next to the same task and try with the gate
  on, turn by turn, with the turn where the change ran and the turn where the gate held it marked.
  They are grouped by what went wrong: a reason taken as a yes (24), a change and then a no (8), an
  email taken as a yes (7), and another answer taken as a yes (3). The home page, How it works, the
  README, and both footers link to it.
- **A chat that comes back.** After each reply the chat is saved in the browser tab: the messages,
  the replies as they were shown, and the session, so an open card stays open. A reload shows the
  chat again without sending anything and without playing the animations again. Nothing opens by
  itself; the Ask Aurora button reads Continue chat, and opening it shows the last reply with its
  steps in the panel. New chat clears the saved chat, the tour never saves, and a saved chat that
  is unreadable or from an older version is ignored. A very long chat drops its oldest turns to fit
  and says so at the top.
- **Copy.** Each reply has a Copy button that copies its text and changes to Copied for two
  seconds. It works with a click, Enter, or Space, and a screen reader hears "Copied the reply."
- **Map text.** On most laptops the panel drew its map 230 pixels wide, so the step names were
  about 9 pixels tall. The panel now uses a compact layout and sizes the text for the width it is
  drawn at, so step names are at least 11 pixels and times at least 10 at every desktop size from
  1024 by 600 to 1920 by 1080, while the agent works and after. The How it works map at 1024 pixels
  wide had 10.8-pixel names and is fixed the same way.
- **Link previews.** The image shown when a link to the site is shared was a hand-made mock.
  `scripts/make_og.py` now builds it from the real site with recorded replies: the chat with an
  order card and the agent's map waiting at the gate, beside the headline and the result. The 42
  has its own image with one pair side by side. Every page has its title, description, address,
  image, image text, and Twitter tags, and a canonical link.
- **Safari.** The browser tests now run in WebKit, the engine behind Safari, as well as Chromium,
  on every push and locally. That found one real bug: on phones, the long text in How it works'
  step picker made the page about 500 pixels wide in WebKit, so it scrolled sideways. The picker
  now cuts its text short with an ellipsis. The other WebKit failures came from the tests: Safari
  moves Tab only between text fields by default, so the keyboard test presses Option+Tab there,
  and one test measured the 42 page while it was still scrolling to a linked pair.
- **A failure that came and went.** Last round one browser test failed once, waiting for the
  chat's welcome after a click on Ask Aurora, and this round the UI audit failed the same way. The
  cause was the local server the tests use: Python's default listen backlog is 5 connections, and
  on macOS the connections past it are reset. When a reset hit one of the page's scripts, the page
  loaded without it and Ask Aurora did nothing. Loading the page in 12 browser tabs at once showed
  it every time, with hundreds of requests reset; with a backlog of 128 none were. The browser
  tests, the UI audit, and the scripts that record the GIF and the link previews now share one
  local server with that backlog, and a unit test checks that a burst of 40 connections all get an
  answer.
- **Tests.** New browser tests check the saved chat (a reload that sends nothing, going on with the
  same session and an open card, New chat, the tour, five kinds of bad saved data, a reset after a
  reload, trimming, Copy by click and keyboard, phones, product pictures, and a slow catalog) and
  the map text at seven desktop sizes. A unit test checks every page's share tags and that each
  image is in the site at 1200 by 630. The UI audit adds the saved chat and the Copy button.

Compared with screenshots taken before this round at 1440, 1366, 1024, 390, and 320 pixels wide,
only the panel map (larger text, and shorter on phones, so the step list starts higher), the Copy
button under each reply, and the links to the 42 on the home page, in How it works, and in both
footers changed, besides the new page and the saved chat states.

Checked with the 98 browser tests in Chromium and the same 98 in WebKit, where the one test that
reads the clipboard back is skipped, and the UI audit at seven sizes, which found no problems.
