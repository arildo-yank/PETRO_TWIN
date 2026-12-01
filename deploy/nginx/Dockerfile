# PETRO TWIN — frontend build + nginx reverse proxy
# Build context is the REPO ROOT.
FROM node:20-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM nginx:1.27-alpine
# Static SPA (includes /logix_case_study.pdf copied from frontend/public).
COPY --from=build /app/dist /usr/share/nginx/html
# ${DOMAIN} is substituted at container start by the nginx entrypoint (envsubst).
COPY deploy/nginx/app.conf.template /etc/nginx/templates/default.conf.template
