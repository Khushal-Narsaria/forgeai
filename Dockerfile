# Hugging Face Spaces (Docker SDK) / Render image for the ForgeAI workbench.
# Stage 1 builds the React UI (ui/ -> web/dist); stage 2 runs FastAPI, which serves the API and the built UI.
# The hosted app needs a model endpoint: set FORGE_PROVIDER=openai, FORGE_BASE_URL, FORGE_API_KEY and FORGE_MODEL
# to any OpenAI-compatible server hosting a small open model. Committed demo builds are browsable without a model.
FROM node:22-slim AS ui
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci
COPY ui/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY forgeai ./forgeai
COPY prompts ./prompts
COPY demos ./demos
COPY runs ./runs
COPY --from=ui /web/dist ./web/dist
ENV PYTHONUNBUFFERED=1 FORGE_CACHE=/tmp/forge-cache
EXPOSE 7860
CMD ["python", "-m", "forgeai", "serve", "--host", "0.0.0.0", "--port", "7860"]
