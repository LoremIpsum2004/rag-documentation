FROM node:22-alpine AS adapter
WORKDIR /build
RUN npm install --no-package-lock --ignore-scripts keycloak-js@26.2.5

FROM nginx:1.30.8-alpine
COPY --from=adapter /build/node_modules/keycloak-js/lib/ /usr/share/nginx/html/vendor/keycloak/
COPY index.html /usr/share/nginx/html/index.html
COPY nginx.conf /etc/nginx/conf.d/default.conf