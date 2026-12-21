# Ask Claude from a live page

## Why

A live page (Market Flows, the portfolio brief) is read in the browser, but questions about it today mean
switching back to the terminal. Brandon wants to ask free-form questions about anything on the page from the page
itself, answered in a chat panel there, through his Claude account (claude.ai Max login), not API credits. Flipping
back to the CLI for the answer is the broken experience this removes.

## Goals

- A chat bar at the bottom of every live page, and a double-click on a card's heading that opens the same chat.
- Answers stream into a panel on the page.
- The answer has the context of the Claude Code session that built the page when that session can be resumed, and
  the page's own data when it cannot.
- Runs `claude -p` on the user's subscription login; never bills an API key.
- The chat can read and look things up but cannot act: no orders, no publishing, no settings changes, no file
  writes.

## Non-goals

- Static (claude.ai Artifact) pages: there is no local server behind them.
- Delivering the question into the running terminal session or showing the answer there.
- Chat while the live server is off (20:00 to 04:00 New York) or stopped; the bar says it is unavailable.
- Chat history across browsers or machines.

## Anti-goals

- A page chat that can place, preview or cancel an order, publish an artifact, send a message, or change a setting.
- A chat that silently falls back to an API key and spends credits.
- A question that reaches the build session's own transcript and changes it.

## Constraints

- Server: `lib/second_opinion/live/server.py`, stdlib `ThreadingHTTPServer`, 127.0.0.1 only, every route under a
  random token path segment. Pages register through `POST /<token>/register` from
  `skills/get-started/scripts/live_server.py ensure`.
- Page JS lives in `lib/second_opinion/page.py` (shared by both pages), no external scripts.
- `claude` CLI 2.1.353: `-p`, `--resume <id>`, `--fork-session`, `--output-format stream-json`,
  `--allowedTools`/`--disallowedTools`, `--append-system-prompt`. Sessions resume only from the project directory
  they were started in.
- Scripts can read the building session's id from `CLAUDE_CODE_SESSION_ID`.

## Approaches considered

1. **Fork the build session (picked, with 2 as fallback).** The first question runs
   `claude -p --resume <build session> --fork-session`; follow-ups resume the fork. Full context of the run,
   including the reasoning behind the written analysis; the original transcript is untouched. Each answer replays
   the whole session, so long sessions are slower and use more of the plan's usage limit.
2. **Fresh session seeded with the page.** A new `claude -p` session told where the page's inputs are, with the
   Second Opinion skills available. Fast and always available, but it cannot explain reasoning that is not on the
   page.
3. **Deliver into the running terminal session.** Rejected: needs the terminal open and idle, and the answer lands
   in the terminal, which is the experience being removed.

Brandon picked 1 with 2 as fallback, and read-only tools.

## Design

### What a page knows about its session

`live_server.py ensure` adds to each register body: `session_id` (from `CLAUDE_CODE_SESSION_ID`, omitted when
unset), `session_cwd` (the current working directory) and `claude_path` (the `claude` executable found on `PATH`).
`Page` keeps them. A page registered without a session id chats in fallback mode from the first question. The last registration of a
page wins (my call): if a subagent, a scheduled run or a later session re-registers it, its session id replaces the
old one, and a session that cannot be resumed falls back to page mode as below.

### The chat route

- `POST /<token>/chat?page=<name>` with JSON `{"question": str, "card": str|null, "new": bool}`. The question is
  at most 4,000 characters; a body over the limit gets 413. `card` is the id of the card the person double-clicked,
  if any. `new: true` drops the page's chat session and starts over.
- The response is `text/event-stream` on the same request: `{"type": "text", "text"}` chunks as the answer is
  written, then `{"type": "done", "mode": "session"|"page"}` or `{"type": "error", "message"}`.
- One question at a time per page: a second POST while one runs gets 409. `DELETE /<token>/chat?page=<name>`
  cancels the running one (kills the process).
- Time limits (my call): 120 seconds to the first text, 300 seconds in all. In session mode, a first-text timeout
  kills the process and retries the question once in page mode, with the page-mode note. Past 300 seconds the
  process is killed and reported as an error.

### Running Claude

- **First question, session mode:** `claude -p --resume <session_id> --fork-session --output-format stream-json
  --verbose` in `session_cwd`. The new session id from the stream's init message is stored as the page's chat
  session.
- **Follow-ups:** `--resume <chat session>` without `--fork-session`.
- **Fallback (page mode):** when the page has no session id, or the resume fails before any text arrives (missing
  session, wrong directory), run `claude -p` with no resume and an `--append-system-prompt` naming the page, when it
  was built, and the absolute paths of its inputs: the fragment, the input JSON, and the summary JSON when there is
  one. The stored chat session is that new session; the stream's `done` says `mode: "page"`, and the panel shows a
  one-line note: "Answering from the page's data; the session that built it could not be resumed."
- **Every question** is wrapped: "Question from the <page> page built <time> (live chat panel; answer briefly in
  plain language; read-only, take no actions): <question>". A double-clicked card adds "About the <card title>
  card." The Second Opinion rules still apply: no buy, sell or hold calls.
- **Billing:** before the first question of a chat session the server runs `claude auth status` and refuses
  unless `authMethod` is `claude.ai` (my call, from the anti-goal); the refusal names the method found. The child
  process also runs with `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and `CLAUDE_CODE_USE_BEDROCK`
  and `CLAUDE_CODE_USE_VERTEX` removed from its environment, so the CLI uses the claude.ai login. If the CLI reports
  that it is not logged in, the error says to run `claude auth login`.
- **Chat sessions** are kept per page in memory and in `<data dir>/live/chat.json`, so a server restart keeps the
  conversation. Re-registering a page (a new run) clears its chat session.

### Read-only tools

- The process gets `--allowedTools` for `Read`, `Grep`, `Glob`, `WebSearch`, `WebFetch`, and `Bash` limited to the
  plugin's read-only scripts (quotes, history, indices, indicators, earnings, flows, filings, holdings, valuation
  and risk readers, `settings.py get`).
- `--disallowedTools` names `Edit`, `Write`, `NotebookEdit`, every MCP tool, and `Bash` patterns for the order
  scripts (preview, place, cancel), `settings.py set`, `live_server.py`, `etrade-login.py`, `git` and `rm`.
- The launch adds `--permission-mode dontAsk --permission-prompts none --strict-mcp-config` (my call): nothing
  is prompted, anything not allowed is denied, and no MCP server loads. User and project settings still load, so
  the plugin's skills and hooks stay; their allow rules can add tools, and the deny list above wins over any allow
  rule. Tests prove the deny list holds with an allow rule in settings that would otherwise permit an order script.

### The panel

- **Chat bar:** a slim bar fixed at the bottom of the page reading "Ask Claude about this page". It grows to a text
  field on hover or focus. Enter sends; Shift+Enter adds a line.
- **Double-click:** a double-click on a card or a top stat tile opens the panel with the field focused, showing
  "About: <title>" with an x to clear it, and sends that card as `card`. Its heading always works; anywhere else in
  it (background, padding, a chart) works unless the double-click selected a word or number, which stays selected
  to copy (Brandon's call after the first build). The headline analysis card (no `h2`) is named "Headline analysis";
  a tile is sent as `card: "tile:<label>"` (the server cleans it to one line of at most 40 characters and asks "About
  the <label> tile."), because tiles are drawn after load and the built page cannot name them. A double-click outside
  every card does nothing. Later: a chart or table inside a card as its own context.
- **Panel:** slides up from the bar over the lower part of the page. It holds the conversation, newest at the bottom,
  answers rendering as they stream, a Stop button while one runs, and a "New chat" button. Esc closes it; the
  conversation stays.
- Answers render as plain text with paragraphs, lists and bold kept, all escaped: no HTML from the answer reaches
  the page.
- The conversation shown on the page is kept in `sessionStorage` per page, so a reload keeps it.
- It works in both themes and on a phone width. A frozen page (built on an earlier day) still chats while the
  server runs (my call: asking about yesterday's brief is legitimate). When the server is gone, the bar reads
  "Chat is off while the live server is off" and does not send.

### Security

The routes sit under the same random token as the page. POST and DELETE require `Content-Type: application/json`
and an `Origin` header that matches the server's own origin, so another site open in the browser cannot post a
question.

## Left to the builder

- The exact allowlist of read-only script patterns, held to the rule above.
- How `stream-json` events map to text chunks (assistant text deltas only; tool use is not shown, but the panel
  shows "Looking something up…" while a tool runs).
- Panel styling within the page's existing variables and components.
