# Twiggy Genie
    pip install -r requirements.txt
    uvicorn app.main:app --port 8000
    pytest
Test token:
    curl -X POST localhost:8000/api/eval/token -H 'Content-Type: application/json' -d '{"diet":"veg","allergens":[],"city":"Pune"}'
MCP endpoint: `/mcp` with `Authorization: Bearer <token>`.
Assumptions: no delivery fee; travel speed 25 km/h; set `ENFORCE_HOURS=0` to ignore opening hours while testing.
