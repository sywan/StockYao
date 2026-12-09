FROM node:22-alpine
WORKDIR /app
COPY package*.json ./
RUN npm ci --fetch-timeout=30000 --fetch-retries=2 --no-fund
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev"]
