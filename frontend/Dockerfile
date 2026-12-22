ARG NODE_IMAGE=node:24.15-alpine@sha256:d1b3b4da11eefd5941e7f0b9cf17783fc99d9c6fc34884a665f40a06dbdfc94f
ARG NGINX_IMAGE=nginx:alpine@sha256:7fc0fb4af7bf006aeb31aea88069976060f8f0a0a86b667126742cc17f4e31ae
FROM ${NODE_IMAGE} AS build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build
# 构建时压缩一次，保留原文件供不接受 gzip 的浏览器使用。
RUN set -eu; \
    for asset in dist/assets/*.js dist/assets/*.css; do \
        [ -f "$asset" ] || continue; \
        gzip -9 -c "$asset" > "$asset.gz"; \
        touch -r "$asset" "$asset.gz"; \
    done

FROM ${NGINX_IMAGE}

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
