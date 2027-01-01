FROM alpine:3.23
RUN apk add --no-cache chromium nodejs npm font-noto-cjk && adduser -D -u 11001 operator
WORKDIR /app
COPY package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund && npm cache clean --force
COPY server.cjs outline.cjs ./
COPY desk ./desk
USER operator
ENV HOME=/profile
CMD ["node","server.cjs"]
