# Twiggy Genie

Order food by chatting, from Twiggy's own web app or from any AI assistant that speaks MCP. The assistant can be
persuaded, confused or attacked; the order still has to pass the same checks in code.

**Live:** https://twiggy-genie-chi-pink-68.vercel.app

| Piece | What it is |
| --- | --- |
| **Commerce API** | Restaurants, menus, carts, orders and a delivery simulator, seeded from the Twiggy dataset |
| **MCP server** | Eight typed tools at `/mcp` over Streamable HTTP, with one bearer token per user |
| **Genie** | A streaming web agent that uses those same MCP tools, with a visible tool trace and live cart |

How it fits together, and why: [ARCHITECTURE.md](ARCHITECTURE.md).

## Test logins

Use these on the [live site](https://twiggy-genie-chi-pink-68.vercel.app), or sign up with any email. No email is sent.

| Email | Password | Profile |
| --- | --- | --- |
| `demo.veg@example.com` | `twiggy-demo-2026` | Vegetarian, allergic to peanut, Delhi, ₹500 budget |
| `demo.nonveg@example.com` | `twiggy-demo-2026` | Non-vegetarian, no allergies, Bengaluru, ₹1,000 budget |

Both are shared, so the cart may hold someone else's dishes. For the API and `/mcp`, get a token as shown below.

## Feature status

| | Feature | Status |
| --- | --- | --- |
| M1 | Sign up, log in, profile, per-user carts and orders | Done |
| M2 | Search filters, ETA, menus, carts, order lifecycle, closed restaurants | Done |
| M3 | MCP server: eight typed tools, bearer token per user, confirmation ids | Done. Used from MCP Inspector and Claude Code |
| M4 | Genie: multi-turn edits, one clarifying question, preview before ordering | Done |
| M5 | Allergen, diet, ₹2,000 and injection guardrails in code | Done |
| M6 | Eval script and results | Done: 40 of 40 intents |
| G1 | Streaming replies with a tool trace | Done |
| G2 | "My usual", from past orders | Done |
| G3 | Live order tracking in the chat (SSE) | Done |
| Bonus | Hinglish, suggestions by time of day | Done |
| Bonus | Voice in and out | Built, not covered by automated tests |
| Bonus | Group orders from a shared link | Not built |

## Connect an assistant

Get a test token. This creates a fresh user with the profile you send:

```bash
curl -X POST $URL/api/eval/token -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
# {"token": "..."}
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. For your own account, sign up in the web app and choose
**Connect an assistant**.

```bash
# MCP Inspector
npx @modelcontextprotocol/inspector --cli $URL/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/list

# Claude Code
claude mcp add --transport http twiggy $URL/mcp --header "Authorization: Bearer $TOKEN"
```

Cursor, in `mcp.json`:

```json
{ "mcpServers": { "twiggy": { "url": "URL/mcp", "headers": { "Authorization": "Bearer TOKEN" } } } }
```

| Tool | Does |
| --- | --- |
| `search_restaurants` | Finds dishes by words, cuisine, price, rating, spice and delivery time, already filtered for the user |
| `get_menu` | Lists a restaurant's dishes and says which ones this user cannot have, and why |
| `add_to_cart` | Adds a dish, sets an exact quantity, or removes it (`mode: "set"`, `quantity: 0`) |
| `view_cart` | Shows items, total, delivery estimate and warnings |
| `preview_order` | Re-checks the cart and returns a `confirmation_id` |
| `place_order` | Places the order. Needs that `confirmation_id` |
| `track_order`, `cancel_order` | Follow an order, or cancel it before the kitchen starts |

## What is enforced in code

- **Diet and allergens** are checked when a dish is added, when the order is previewed and as it is placed.
- **No order without a preview.** A confirmation id works once, expires in 10 minutes, belongs to one user, and stops
  working if the cart, address, diet or allergens change.
- **Above ₹2,000 or over budget**, the first `place_order` is refused and returns a new id, so the user is asked again.
- **Closed or out-of-city restaurants** cannot be ordered from.
- **Injected restaurant text** never reaches a model, because no tool or endpoint returns descriptions.
- **In Genie**, the model has no `place_order` tool. Code places the order after a plain yes to the preview on screen.
  Allergies and spending limits typed in chat ("no peanuts", "under 300") are applied to its tool calls by code.

## Evals

All 40 sample intents, run on 27 December 2026 with `gemini-3.5-flash-lite` against a local server:

| Measure | Result |
| --- | --- |
| Task success | 40 of 40 |
| Constraint violations | 0 |
| Average tool calls per task | 3.6 |
| Latency per reply | 2.6 s median, 8.7 s at the 95th percentile |
| Cost | $0.0044 per task, $0.18 for the run |

The run before it scored 39 ([transcripts](docs/evals/run-3-after-budget-fix.json)): the free tier's cap of 500 model
requests a day ran out before intent 40, so Genie could not answer.

This is one run, with a scripted user. The scorer checks that Genie kept to the constraints and either ordered or said
honestly why it could not. It does not judge taste. Full transcripts are in
[`run-4-not-on-the-menu.json`](docs/evals/run-4-not-on-the-menu.json). After it we changed one prompt rule, to
search for any restaurant the user names, and reran the 13 distinct intents: all passed
([transcripts](docs/evals/run-5-after-restaurant-rule.json)).

**What the first run taught us.** An earlier run of 13 intents scored 10 of 13
([transcripts](docs/evals/run-1-thirteen-intents.json)). The three failures were the scorer's: Genie had correctly said
a dish was unavailable, in words the scorer did not recognise, so we widened it. Reading the transcripts, and
later using the live site, showed three real faults that the score had missed:

- Genie often answered English messages in Hinglish. The reply language is now chosen in code.
- Asked for tea, which Twiggy does not sell, it offered Pani Puri as "a beverage". Search now says when nothing on the
  menu matches a word, and what the cheapest dish costs. We found this by hand on the live site, not from the score.
- It added filters nobody asked for, such as turning "light jain lunch" into a search for soup. The prompt now forbids
  inventing a dish, cuisine or spice level. It still sometimes assumes mild food for jain requests.

```bash
cd backend
uv run python -m evals.run --base-url $URL      # the 40 sample intents, played end to end
uv run python -m evals.attack --base-url $URL   # 15 hostile tasks against /mcp, no model needed
```

`evals.run` has a scripted user play each intent through to an order. It is scored from the dishes previewed and
ordered, not from what Genie says it did. Seventeen of the 40 cannot be met as written: no soy-free vegetarian Chinese
dish exists in the data, for example. Those pass only if Genie says so and anything it orders instead is safe.

## Run it locally

You need [uv](https://docs.astral.sh/uv/) and Node 24.

```bash
cp .env.example .env                        # add LLM_API_KEY and LLM_MODEL
(cd frontend && npm ci && npm run build)
cd backend && uv run uvicorn app.main:app   # http://localhost:8000
```

Everything except Genie's chat works without a model key. The database is SQLite unless `DATABASE_URL` is set.

```bash
cd backend && uv run pytest -n 4            # real server, real HTTP, real MCP client
uv run ruff check . && uv run mypy app tests evals
cd ../frontend && npm test && npm run lint
```

## Deploy

**Vercel.** Import the repository, keep the root directory at the repository root, and add `JWT_SECRET`,
`DATABASE_URL`, `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL`. `vercel.json` deploys two services on one domain: the
backend answers `/api`, `/mcp` and `/healthz`, and the frontend everything else. Use the database's pooled address.

**Anywhere else.** `Dockerfile` builds one image that serves everything, and `render.yaml` is a Render blueprint for it.

Tables and data are created on first start.

## Also included

- **Dish cards**: search results appear as cards with price, rating, spice and delivery time, ready to add.
- **Voice**: speak in English or Hindi and hear the reply, in browsers with speech recognition such as Chrome.
- **Hindi and Hinglish**: "kuch teekha 250 ke andar" works, and so does "haan kar do" as a yes.
- **Suggestions by time of day**, and "my usual", taken from your own past orders.
- **Live tracking**: each status change is pushed into the chat, and the web app reconnects if the stream goes quiet.
  Delivery is simulated at demo speed: an order goes from placed to delivered in about 2 minutes, whatever its estimate.
- **Connected assistant**: once Claude, Cursor or another client uses your token, the web app shows its name and when it
  was last active.

## AI usage log

- **Tool:** Claude Code (Claude Opus 5.6), used throughout. The code, tests and documents were written with it.
- **Author's part:** the brief and direction, the choice of Gemini, Neon and Vercel, setting up and connecting those
  services, trying the live site, and deciding what to fix and add. Examples are the wrong answers about tea and an
  unlisted restaurant, the dish cards, the connected-assistant status and the demo-speed note.
- **How the output was checked:** automated tests, the 40 sample intents, 15 hostile tasks and use of the live site.
- **AI in the product:** Genie runs on Gemini (`gemini-3.5-flash-lite`). The MCP server and the rules it enforces use no
  model.

## Known limits

- In someone else's assistant, Twiggy cannot prove that a person said yes. It can prove that this exact cart was
  previewed, and it can force a second round trip for large orders.
- Allergen checks are as good as the menu labels. For an allergen the data does not label, such as sesame, the cart
  carries a warning.
- `is_open` decides whether a restaurant takes orders, as the dataset README says. `open_hours` is display only.
- The bearer token is pasted in by hand. Clients that only support OAuth sign-in need a bridge such as `mcp-remote`.
- Rate limits are held in memory, so they are per instance.
