# Nginx image with the React app built inside.

# 1. Build the React app (tsc + vite build) into /app/dist.
FROM node:22-alpine AS build
WORKDIR /app
COPY --from=frontend package.json package-lock.json ./
RUN npm ci
COPY --from=frontend index.html vite.config.ts tsconfig.json tsconfig.app.json tsconfig.node.json ./
COPY --from=frontend public ./public
COPY --from=frontend src ./src
RUN npm run build

# 2. Serve it with Nginx over HTTPS.
FROM owasp/modsecurity-crs:4.25-nginx-alpine-202611190211-lts

USER root
RUN apk add --no-cache openssl \
    && rm -f /etc/nginx/templates/conf.d/default.conf.template \
        /etc/nginx/templates/modsecurity.d/modsecurity-override.conf.template \
    && mkdir -p /etc/nginx/certs /etc/nginx/modsecurity.d \
    && touch /etc/nginx/prometheus.htpasswd \
    && chown -R nginx:nginx /etc/nginx/certs /etc/nginx/conf.d /etc/nginx/modsecurity.d /etc/nginx/prometheus.htpasswd \
    && chmod 640 /etc/nginx/prometheus.htpasswd
USER nginx

COPY conf/nginx.conf /etc/nginx/conf.d/default.conf
COPY --chown=nginx:nginx modsecurity/modsecurity-override.conf /etc/nginx/modsecurity.d/modsecurity-override.conf
COPY --chown=nginx:nginx modsecurity/crs-setup-override.conf /opt/owasp-crs/rules/REQUEST-900-CRS-SETUP-OVERRIDE.conf
COPY --chown=nginx:nginx modsecurity/REQUEST-900-EXCLUSION-RULES-BEFORE-CRS.conf /opt/owasp-crs/rules/REQUEST-900-EXCLUSION-RULES-BEFORE-CRS.conf
COPY --chmod=755 tools/gen-cert.sh /docker-entrypoint.d/15-gen-cert.sh
COPY --chmod=755 tools/create-prometheus-login.sh /docker-entrypoint.d/16-create-prometheus-login.sh
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8443
