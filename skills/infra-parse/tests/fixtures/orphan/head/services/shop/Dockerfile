FROM node:24-alpine AS base
ARG BASE_PATH=/shop

FROM base AS build
COPY . .
RUN npm ci && npm run build

FROM gcr.io/distroless/nodejs24 AS runner
COPY --from=build /app/dist ./
CMD ["server.js"]
