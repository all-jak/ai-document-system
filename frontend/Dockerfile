# syntax=docker/dockerfile:1

FROM node:24-trixie-slim AS builder
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /app
RUN npm install --global pnpm@12

# Packages change less often than the code, so they have a layer of their own.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN --mount=type=cache,target=/pnpm-store \
    pnpm install --frozen-lockfile --store-dir /pnpm-store

COPY . .
# Only used when nothing in front of this server sends /api to the API.
ARG API_URL=http://api:8000
RUN API_URL="$API_URL" pnpm build


FROM node:24-trixie-slim
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000
WORKDIR /app
COPY --from=builder /app/.next/standalone ./
COPY --from=builder /app/.next/static ./.next/static
# This is the user "node". Some hosts want the number, to be sure that it isn't root.
USER 1000
EXPOSE 3000
CMD ["node", "server.js"]
