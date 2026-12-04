# LTS version
FROM node:24-alpine AS builddev

# Base path for the App B must be set during build time.
# Passed from build args when building the docker image.
# Defaults to /app-b if not set
ARG APP_B_APP_BASE_PATH=/app-b
ENV APP_B_APP_BASE_PATH=$APP_B_APP_BASE_PATH

# Install dependencies only when needed
FROM builddev AS builder
# Check https://github.com/nodejs/docker-node/tree/b4117f9333da4138b03a546ec926ef50a31506c3#nodealpine to understand why libc6-compat might be needed.
RUN apk update
RUN apk add --no-cache libc6-compat
# To enable pnpm
RUN corepack enable
WORKDIR /app

COPY . .
RUN npm install -g turbo@^2

# Disable turbo telemetry
RUN turbo telemetry disable
# https://consoledonottrack.com
ENV DO_NOT_TRACK=1

# TODO: Create a pruned version of the monorepo inside an ./out directory.
# Will only contain things needed for this specific application.
# RUN turbo prune app-b --docker

FROM builddev AS installer
RUN apk update
RUN apk add --no-cache libc6-compat
# To enable pnpm
RUN corepack enable
WORKDIR /app

COPY --from=builder /app .
RUN rm -rf node_modules .turbo
RUN pnpm install --frozen-lockfile

# Build the project
# Disable telemetry during the build.
ENV NEXT_TELEMETRY_DISABLED 1
# Disable turbo telemetry
RUN pnpm turbo telemetry disable
# https://consoledonottrack.com
ENV DO_NOT_TRACK=1

RUN pnpm turbo build --filter=app-b

# Copy all files and run distroless as nonroot user
FROM gcr.io/distroless/nodejs24-debian13:nonroot AS runner
WORKDIR /app

COPY --from=installer --chown=nonroot:nonroot /app/apps/app-b/.next/standalone ./
COPY --from=installer --chown=nonroot:nonroot /app/apps/app-b/.next/static ./apps/app-b/.next/static
COPY --from=installer --chown=nonroot:nonroot /app/apps/app-b/public ./apps/app-b/public

USER nonroot

# https://consoledonottrack.com
ENV DO_NOT_TRACK=1
ENV NODE_ENV="production"
ENV NEXT_TELEMETRY_DISABLED=1
ENV PORT 8085
ENV HOSTNAME 0.0.0.0

EXPOSE 8085
CMD [ "apps/app-b/server.js" ]
