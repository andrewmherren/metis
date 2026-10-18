// Refuse to run against a real model: these tests send many answers, and must cost nothing.
export default async function globalSetup(): Promise<void> {
  const base = process.env.API_URL ?? "http://backend:8000";
  const health = await (await fetch(`${base}/api/health`)).json();
  if (health.llm !== "fake") {
    throw new Error(
      `The backend is using the "${health.llm}" model. Run the e2e tests against the fake ` +
        "model: LLM_PROVIDER=fake docker compose up -d backend",
    );
  }
}
