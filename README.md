# AIVid

Private single-owner video production workspace. The repository is public; never commit credentials.

Deployment: create a Neon PostgreSQL project, copy its TLS connection string, then create a Render Blueprint from this repository and set DATABASE_URL. Use the generated STUDIO_PASSWORD with username admin. Open the Render service URL after deployment. Optional OPENAI_API_KEY and OPENAI_MODEL are set only in Render Environment.

Render Free is intended for short preview renders. The saved storyboard lives in Neon; video, subtitles and thumbnail are temporary and must be downloaded before restart or the next render. No automatic YouTube publishing.
