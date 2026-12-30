# Exact (074): `USE_DOCKER=1 make test` runs vitest here, and jsdom needs Node 22.22.2 or newer.
FROM node:22.24.0-slim
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
