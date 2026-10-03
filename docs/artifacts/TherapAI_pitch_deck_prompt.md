# TherapAI pitch-deck generation prompt

Create a premium 12-slide pitch deck for **TherapAI**, a private, desktop-first emotional-wellness companion. The deck should visualize a working software prototype today and a scalable mobile, smart-home, and physical-device platform tomorrow.

## Audience and purpose

The audience is early-stage investors, technical product partners, privacy/safety advisors, and design partners. The purpose is to communicate the product vision, demonstrate thoughtful execution and trust architecture, and secure prototype partnerships and development runway.

Do not present TherapAI as a therapist, doctor, diagnostic tool, medical device, or crisis service. Do not invent market-size numbers, clinical outcomes, model accuracy, traction, partnerships, revenue, regulatory approval, or user testimonials. If information is not provided, label it **Hypothesis**, **To validate**, or **Placeholder**.

## Product foundation

- TherapAI is a native Windows desktop application built with Python and PySide6/QML - not a browser dashboard.
- The current prototype includes daily check-ins, encrypted local chat history, supportive Gemini-powered conversation through a provider-neutral gateway, deterministic safety routing, a visible webcam preview, local facial-expression estimation, local voice transcription, privacy controls, and an environment simulator foundation.
- Raw camera frames and microphone recordings are processed locally and deleted. Only text or a short derived uncertainty-aware observation may reach the cloud chat model.
- The user's self-report is always the primary source of truth. Camera and voice signals are optional, uncertain, correctable observations - never a diagnosis.
- TherapAI can suggest bounded wellbeing actions such as breathing, journaling, music, or softer lighting. It never controls a device without explicit preview and confirmation.
- The first commercial MVP is English-only and 18+. Ages 15-17 require a separately reviewed child-safety, guardian-consent, clinical, privacy, and legal design.
- The current desktop profile is local to one Windows account. Future scale introduces OIDC accounts, short-lived tokens, PostgreSQL sync, tenant isolation, a Flutter mobile client, Home Assistant integration, and a Raspberry Pi-class physical TherapAI device.

## Required slide narrative

1. **Cover / vision** - “TherapAI: a private wellbeing companion that helps you reflect, reset, and shape your space.” Use one striking native desktop hero mockup.
2. **Problem** - Show the fragmented current experience: journaling, generic AI chat, mood tracking, calming media, and smart-home controls are separate; sensitive processing is opaque; emotion products overclaim certainty.
3. **Who it serves** - Visualize three personas: the private reflector, the overwhelmed professional, and the connected-home user. Focus on jobs to be done, not demographics.
4. **The product loop** - A clear flow: **Check in → Express → Reflect → Choose → Act → Learn**. Show typed/voice input, optional local expression signal, supportive conversation, one suggested action, and feedback.
5. **What works now** - Label as **Working prototype**. Show native desktop UI, encrypted local history, daily check-in, Gemini cloud chat, deterministic safety, camera landmarks/expression estimate, and local voice transcription.
6. **Trust is the product** - Self-report first; uncertainty visible; raw media local and temporary; text retention encrypted; export/delete; human confirmation before environment actions; wellness-only positioning.
7. **Multimodal without surveillance** - Show a privacy-preserving signal pipeline: camera/audio on device → temporary processing → optional derived observation/transcript → bounded context → LLM. Never show raw biometric data stored in a cloud database.
8. **Scalable architecture** - Diagram: PySide6/QML desktop → typed application/safety core → encrypted SQLite + local model adapters → stateless FastAPI/Vercel gateway → Gemini primary and optional failover. Add future Flutter, Home Assistant, and physical device as dotted extensions.
9. **Roadmap** - Separate **Now**, **Next**, and **Future**. Now: desktop loop and multimodal baseline. Next: self-report-first support engine, insights, environment simulator, accessibility, packaging. Future: accounts/sync, mobile, Home Assistant, physical device.
10. **Business model hypotheses** - Do not fabricate certainty. Present testable options: consumer subscription, premium local model packs, smart-home/physical device bundle, or partnerships. Include the validation questions needed before choosing.
11. **Defensibility and why now** - Emphasize the private context loop, explicit safety contracts, multimodal quality evaluation, local-first data design, replaceable providers, and shared contracts across desktop/mobile/device clients.
12. **Ask** - Request prototype design partners, privacy/clinical safety advisors, smart-home integration partners, and development runway. End with the promise: “Support that listens - without claiming to know you better than you know yourself.”

## Visual direction

- Premium, minimal, futuristic, soothing dark UI.
- Palette: near-black navy `#07131D`, deep blue-black `#102433`, mint `#65DBC7`, soft blue `#73ADFF`, warm white text.
- Use generous whitespace, refined typography, rounded native software surfaces, subtle depth, and restrained glow.
- Create realistic desktop software mockups, a concise privacy architecture diagram, a calm product-loop diagram, and one restrained mood-trend visualization.
- Use a single luminous visual thread to connect check-in, conversation, suggestion, and room environment across the deck.
- Keep each slide to one idea, one strong headline, and no more than 3-5 supporting points.
- Add concise speaker notes for every slide.
- Prefer product UI and abstract environmental imagery over human stock photography.
- Avoid therapy clichés, medical/hospital imagery, humanoid robots, brain graphics, neon cyberpunk, smiling-headshot collages, and dense dashboard templates.

## Accuracy and tone rules

- Clearly label **Working prototype**, **Next**, **Future**, and **Hypothesis**.
- Use “facial-expression observation” or “local expression signal,” never “detects your true emotion.”
- Use “emotional-wellness companion,” never “AI therapist.”
- Do not claim clinical effectiveness or crisis capability.
- Do not add market statistics unless they are cited from a source I later provide.
- Write in calm, confident, technically credible language. Avoid hype such as revolutionary, mind-reading, cures, perfect accuracy, or replaces therapy.

Generate the complete deck with slide titles, slide copy, visual composition instructions, charts/diagrams, and speaker notes. Make the final result feel like a polished product-company pitch rather than a generic AI template.
