# The web app: static React files behind nginx. The same image runs under docker compose and on Cloud Run;
# nginx.sh writes the config from PORT and API_UPSTREAM when the container starts.
FROM node:22-alpine AS build
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npx vite build

FROM nginx:1.27-alpine
COPY --from=build /web/dist /usr/share/nginx/html
COPY frontend/nginx.sh /docker-entrypoint.d/40-claimproof.sh
RUN chmod +x /docker-entrypoint.d/40-claimproof.sh
ENV PORT=80 API_UPSTREAM=""
EXPOSE 80
