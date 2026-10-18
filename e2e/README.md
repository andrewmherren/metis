# End-to-end tests

A real browser (Playwright) against its own stack (TECH_SPEC D12): `backend-e2e` and
`frontend-e2e`, always on the fake model and their own database (`app_e2e`), so runs are free
and deterministic, never touch development data, and leave your dev backend alone.

```bash
docker compose --profile e2e run --rm e2e        # starts the e2e stack, runs the tests
docker compose --profile e2e stop                # optional: stop the e2e stack afterwards
```

The tests still refuse to run if the backend they reach isn't on the fake model.

Each test creates its own map (topics start with "e2e:") and deletes it afterwards. On a
failure, a trace is kept in `e2e/test-results/` and the report in `e2e/playwright-report/`.
