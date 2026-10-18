# End-to-end tests

A real browser (Playwright) against the running dev stack (TECH_SPEC D12). The backend must
use the fake model so runs are free and deterministic; the tests refuse to run otherwise.

```bash
LLM_PROVIDER=fake docker compose up -d backend    # free, canned model
docker compose --profile e2e run --rm e2e         # run the tests
docker compose up -d backend                      # back to your configured model
```

Each test creates its own map (topics start with "e2e:") and deletes it afterwards. On a
failure, a trace is kept in `e2e/test-results/` and the report in `e2e/playwright-report/`.
