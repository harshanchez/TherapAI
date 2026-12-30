# Vercel deployment boundary

TherapAI is a native desktop product. Vercel hosts only the stateless Python cloud-chat proxy; it does not host the Windows application, SQLite database, webcam/microphone workers, downloaded AI model weights, or retained user history.

## Before deployment

The project owner must provide:

1. A Vercel account, team/project, and deployment authorization.
2. A Google AI Studio project and Gemini API key. Google lists India as a supported Gemini Developer API region. The prototype uses the free tier; free-tier content may be used by Google to improve its products, so use synthetic/non-sensitive test conversations only.
3. Optionally, a Groq account and API key for free-tier failover to GPT-OSS 120B. A message reaches Groq only when Gemini fails. This is resilience for testing, not a production availability guarantee.
4. A production desktop-to-API authentication design. Do not reuse a single hard-coded client secret; use short-lived, user-bound tokens after accounts are deliberately introduced.
5. An external managed PostgreSQL service only when cloud history/sync is intentionally added.
6. Reviewed privacy notice, terms, region-specific crisis resources, and professional/legal approval for public launch wording. The MVP remains 18+.

## Deploy after credentials exist

1. Create the Vercel project from this repository.
2. In Google AI Studio, create a Gemini API key. Set these encrypted Vercel environment variables: `THERAPAI_CLOUD_PROVIDER_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`, `THERAPAI_CLOUD_PROVIDER_KEY=<Gemini key>`, and `THERAPAI_CLOUD_PROVIDER_MODEL=gemini-helium` (or a deliberately tested replacement model ID).
3. Optional: create a Groq API key and set `THERAPAI_CLOUD_FALLBACK_BASE_URL=https://api.groq.com/openai/v1`, `THERAPAI_CLOUD_FALLBACK_KEY=<Groq key>`, and `THERAPAI_CLOUD_FALLBACK_MODEL=openai/gpt-oss-120b`.
4. Also set a long random `THERAPAI_API_TOKEN` in Vercel. This is required in Vercel deployments and is a temporary development gate, not commercial authentication.
5. Configure the desktop process with `THERAPAI_CLOUD_API_URL`, `THERAPAI_DESKTOP_CHAT_MODE=cloud`, and the same temporary value as `THERAPAI_DESKTOP_API_TOKEN`; never include model-provider keys. The desktop UI intentionally has no endpoint/token entry field.
6. Replace the shared development token with user-bound authentication and add per-user rate
   limits before exposing the endpoint publicly.
7. Exercise `/health` and the chat contract against a staging deployment, then run the safety fixtures.

## Response delivery

`/v1/cloud-chat/stream` uses server-sent events. It sends a `status` event promptly, then a
`final` event only after the complete provider response has passed deterministic output safety
screening. If generation fails after the stream has opened, it sends one `error` event with a
`detail` message instead of `final`. It intentionally does not forward raw provider tokens to the desktop. This keeps the
existing safety boundary intact, although first visible text still depends on full provider
generation time. Reducing that delay further requires an approved incremental moderation design,
not simply forwarding unchecked model output.

Before a commercial or real-user pilot, move Gemini to a paid project (where Google states prompts and responses are not used to improve its products), complete a data-processing/privacy review, and replace the shared development token with user-bound authentication. Free quotas and preview models can change and are not an uptime commitment.

## Multiple users

The desktop MVP intentionally has one profile per Windows account. The local encrypted database and Gemini secrets file are scoped to that account; a shared Windows account must not be treated as multiple TherapAI users. A production service needs sign-in, a server-side user identifier on every record, authorization checks on every read/write/delete, per-user rate limits, account export/deletion, and short-lived desktop tokens. Do not solve multi-user support by sharing one Gemini/Groq key or one SQLite file across people.

## Why the separation is required

Vercel Python Functions can host the thin FastAPI boundary and stream responses, but function bundle/memory/runtime limits make them unsuitable for a desktop executable or multi-gigabyte local model packs. Durable user history belongs in local SQLite now and a deliberately chosen external database later.
