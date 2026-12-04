FROM node:24-alpine AS builddev

ARG APP_A_APP_BASE_PATH=/app-a
ENV APP_A_APP_BASE_PATH=$APP_A_APP_BASE_PATH

FROM builddev AS builder
# https://github.com/nodejs/docker-node/tree/b4117f9333da4138b03a546ec926ef50a31506c3#nodealpine
RUN apk update
RUN apk add --no-cache libc6-compat
RUN corepack enable
WORKDIR /app

COPY . .
RUN npm install -g turbo@^2

RUN turbo telemetry disable
# https://consoledonottrack.com
ENV DO_NOT_TRACK=1

FROM builddev AS installer
RUN apk update
RUN apk add --no-cache libc6-compat
RUN corepack enable
WORKDIR /app

COPY --from=builder /app .
RUN rm -rf node_modules .turbo
RUN pnpm install --frozen-lockfile

ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm turbo telemetry disable
ENV DO_NOT_TRACK=1

RUN pnpm turbo build --filter=app-a

FROM gcr.io/distroless/nodejs24-debian13:nonroot AS runner
WORKDIR /app

COPY --from=installer --chown=nonroot:nonroot /app/apps/app-a/.next/standalone ./
COPY --from=installer --chown=nonroot:nonroot /app/apps/app-a/.next/static ./apps/app-a/.next/static

USER nonroot

ENV DO_NOT_TRACK=1
ENV NODE_ENV="production"
ENV NEXT_TELEMETRY_DISABLED=1
ENV PORT=8089
ENV HOSTNAME=0.0.0.0

EXPOSE 8089
CMD [ "apps/app-a/server.js" ]
