FROM golang:1.23-alpine AS build
WORKDIR /src
COPY . .
RUN CGO_ENABLED=0 go build -buildvcs=false -o /out/ ./cmd/...
FROM alpine:3.20
COPY --from=build /out/ /usr/local/bin/
COPY testdata/ /srv/seed/
RUN mkdir -p /data/queue /data/raw /data/facts /data/vehicles /data/history /data/accounts && chown -R 65534:65534 /data
USER 65534:65534
