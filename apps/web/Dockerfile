FROM node:24-alpine AS builder

WORKDIR /app
COPY tsconfig.base.json ./
COPY apps/web/package.json apps/web/
RUN npm install --prefix apps/web

COPY apps/web/ apps/web/
RUN npm run build --prefix apps/web

FROM nginx:alpine
COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/apps/web/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
