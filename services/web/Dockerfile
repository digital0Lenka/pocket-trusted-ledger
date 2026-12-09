# ---- build stage ------------------------------------------------------------------------------
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json ./
# no package-lock is committed, so `npm install` (not `npm ci`)
RUN npm install --no-audit --no-fund
COPY . .
RUN npm run build

# ---- runtime stage: non-root nginx on :3000 (docker-compose publishes 3000:3000) ------------------
FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=5 \
  CMD wget -qO- http://127.0.0.1:3000/ >/dev/null || exit 1
CMD ["nginx", "-g", "daemon off;"]
