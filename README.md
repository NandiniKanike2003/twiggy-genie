# Twiggy Genie
Order food from any AI assistant over MCP.

- Live app: https://twiggy-genie-2sfl.onrender.com
- MCP endpoint (Streamable HTTP): https://twiggy-genie-2sfl.onrender.com/mcp
- Free hosting: the first request after inactivity can take 50 seconds or more.

## Get a test token
```
curl -X POST https://twiggy-genie-2sfl.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Pune","budget":500}'
```
Send it to `/mcp` as `Authorization: Bearer <token>`.

Tools: search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order.

## Run locally
```
pip install -r requirements.txt
python -m pytest
python -m uvicorn app.genie:app --port 8000
```
Environment variables: `GEMINI_API_KEY` (needed for the chat), `GEMINI_MODEL`, `MCP_URL`, `ENFORCE_HOURS`.

## Evals
`python run_evals.py` runs the first 25 sample intents (needs `GEMINI_API_KEY`). Model: gemini-3.5-flash-lite.

| Metric | First run | Latest run |
|---|---|---|
| Task success | 19/25 | 21/25 |
| Runs with constraint violations | 0 | 0 |
| Average tool calls | 3.5 | 3.2 |
| Average latency (s) | 5.3 | 4.6 |
| Tokens in / out | 192321 / 2782 | 188709 / 2699 |

Dollar cost was not calculated (no price configured); free-tier key used.

Latest failures: intents 5, 15 and 20 ask for items with no match in that city, so Genie declined (scored as fails).
Intent 4 ("something nice") should have asked a clarifying question and did not pass; it passed in earlier runs.
Refusal intents are only checked for a reply and no violation.

## Assumptions and limitations
- No delivery fee. ETA uses 25 km/h. The default address is the city centre.
- The live app sets `ENFORCE_HOURS=0` so it can be tested at any time. `is_open: false` is still enforced.
- SQLite: users, tokens and orders are lost when the free instance restarts. Get a new token if you see 401.
- Chat history is held in memory. Replies are not streamed. No preference memory or pushed order tracking.
