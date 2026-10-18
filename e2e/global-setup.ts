// The e2e stack (backend-e2e, frontend-e2e) starts with the run; wait until it answers.
// Then refuse to run against a real model: these tests send many answers, and must cost
// nothing. The e2e backend is always on the fake model, so this is a safety net.
export default async function globalSetup(): Promise<void> {
  const base = process.env.API_URL ?? "http://backend-e2e:8000";
  const health = await waitForHealth(`${base}/api/health`, 90_000);
  if (health.llm !== "fake") {
    throw new Error(
      `The e2e backend is using the "${health.llm}" model; it must use the fake one ` +
        "(LLM_PROVIDER: fake for backend-e2e in docker-compose.yml).",
    );
  }
  const page = process.env.BASE_URL ?? "http://frontend-e2e:5173";
  await waitFor(page, 90_000);
}

async function waitForHealth(url: string, timeoutMs: number): Promise<{ llm: string }> {
  const response = await waitFor(url, timeoutMs);
  return response.json();
}

async function waitFor(url: string, timeoutMs: number): Promise<Response> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    try {
      const response = await fetch(url);
      if (response.ok) return response;
    } catch {
      // not up yet
    }
    if (Date.now() > deadline) throw new Error(`${url} didn't come up in ${timeoutMs / 1000}s`);
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}
