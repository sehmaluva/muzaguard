# syntax=docker/dockerfile:1
# Stage 1: Build React application
FROM node:22-alpine AS builder

WORKDIR /app

COPY package*.json .npmrc ./
# Verify build tools and cache npm downloads across builds
RUN --mount=type=cache,target=/root/.npm \
    npm ci --include=dev \
    && ./node_modules/.bin/tsc --version \
    && ./node_modules/.bin/vite --version

COPY . .

# Set default API base URL for same-origin proxying via Nginx
ARG VITE_API_BASE_URL=/api
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL

RUN npm run build

# Stage 2: Serve static distribution via lightweight Nginx
FROM nginx:1.27-alpine

COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
