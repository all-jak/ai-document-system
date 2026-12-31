# syntax=docker/dockerfile:1

# Where this server finds the API. It asks there who is signed in, and sends on what arrives
# under /api, unless something in front of this server does that.
ARG API_URL=http://api:8000

FROM node:26-trixie-slim AS builder
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /app
RUN npm install --global pnpm@12

# Packages change less often than the code, so they have a layer of their own.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN --mount=type=cache,target=/pnpm-store \
    pnpm install --frozen-lockfile --store-dir /pnpm-store

COPY . .
ARG API_URL
RUN API_URL="$API_URL" pnpm build


FROM node:26-trixie-slim
ARG API_URL
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000 \
    API_URL="$API_URL"
WORKDIR /app
COPY --from=builder /app/.next/standalone ./
COPY --from=builder /app/.next/static ./.next/static
# This is the user "node". Some hosts want the number, to be sure that it isn't root.
USER 1000
EXPOSE 3000
CMD ["node", "server.js"]
