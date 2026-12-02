# Node 22 LTS: Node 20 reached end-of-life on 2026-04-30. Keep in step with the
# node-version in .github/workflows/ci.yml.
FROM node:22-alpine AS build

WORKDIR /app

COPY package*.json ./
RUN npm ci

COPY . .

# VITE_API_URL must be baked in at build time (Vite replaces import.meta.env.* statically).
# Pass it via docker-compose build args. Defaults to empty string (relative URLs).
ARG VITE_API_URL=""
ENV VITE_API_URL=$VITE_API_URL

# Optional: a different badge scanner page address. Empty (the default) uses the CRM's own page, frontend/public/booth-scan/index.html.
ARG VITE_BOOTH_SCAN_URL=""
ENV VITE_BOOTH_SCAN_URL=$VITE_BOOTH_SCAN_URL

# The build outgrew Node's default heap (exit 134, "JavaScript heap out of memory").
ENV NODE_OPTIONS=--max-old-space-size=6144

RUN npm run build

# Unprivileged nginx variant: runs as non-root uid 101 and ships a main
# nginx.conf whose default server listens on 8080 (see nginx.conf). It writes
# its pid and temp paths under /tmp, so it works with a read-only root fs when
# /tmp is an emptyDir. Pinned to the current upstream stable line (1.27 was a
# mainline release and no longer gets fixes).
FROM nginxinc/nginx-unprivileged:1.28-alpine

# The base image's default user is 101; COPY as root so the image build can
# write into /etc/nginx and /usr/share/nginx, then drop back to non-root.
USER root
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
USER 101

# Serves on 8080 because non-root nginx cannot bind privileged port 80.
EXPOSE 8080

CMD ["nginx", "-g", "daemon off;"]
