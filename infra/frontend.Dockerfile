FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json tsconfig.json ./
RUN npm ci
COPY shared/ui ./shared/ui
COPY emulator/frontend ./emulator/frontend
COPY monitor/frontend ./monitor/frontend
ARG APP
RUN npx vite build --config ${APP}/frontend/vite.config.ts
FROM nginx:1.27-alpine
ARG APP
ENV BACKEND=${APP}-backend
COPY --from=build /app/${APP}/frontend/dist /usr/share/nginx/html
COPY infra/nginx.conf.template /etc/nginx/templates/default.conf.template
