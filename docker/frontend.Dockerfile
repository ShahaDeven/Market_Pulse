# syntax=docker/dockerfile:1

# MarketPulse console — build the Vite/React app, serve the static bundle from
# nginx, and reverse-proxy the API so the browser's EventSource talks to the
# backend same-origin (no CORS, and SSE streams through unbuffered).

FROM node:22-alpine AS build
WORKDIR /app

# Lockfile layer first for cacheable installs.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

# Source (node_modules/dist are excluded via .dockerignore).
COPY frontend/ ./
RUN npm run build

FROM nginx:alpine
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
