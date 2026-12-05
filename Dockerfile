# GANShield IDS frontend: static Vite build served by nginx.
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --legacy-peer-deps
COPY . .
# The API location is baked into the bundle at build time.
ARG VITE_API_URL=http://localhost:8000
ARG VITE_WS_URL=ws://localhost:8000/ws/live
ENV VITE_API_URL=$VITE_API_URL VITE_WS_URL=$VITE_WS_URL
RUN npm run build

FROM nginx:1.27-alpine
# The image renders /etc/nginx/templates/*.template into conf.d at startup.
COPY deploy/nginx.conf.template /etc/nginx/templates/default.conf.template
# Origins the Content-Security-Policy lets the page call (override at run time).
ENV API_ORIGIN=http://localhost:8000 WS_ORIGIN=ws://localhost:8000
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
