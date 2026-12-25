FROM golang:1.23-bookworm
ENV HOME=/tmp \
    GOPATH=/tmp/go \
    GOMODCACHE=/go/pkg/mod \
    GOCACHE=/tmp/gocache \
    CGO_ENABLED=0 \
    GOPROXY=off \
    GOTOOLCHAIN=local \
    PATH=/usr/local/go/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WORKDIR /workspace
RUN mkdir -p /tmp/goprefetch && cd /tmp/goprefetch \
    && printf 'module prefetch\n\ngo 1.23\n\nrequire gonum.org/v1/gonum v0.15.0\n' > go.mod \
    && GOPROXY=https://proxy.golang.org go mod download gonum.org/v1/gonum@v0.15.0 \
    && chmod -R a+rwX /go \
    && mkdir -p /tmp/go /tmp/gocache \
    && chown -R 10001:10001 /tmp \
    && groupadd -g 10001 sandbox && useradd -u 10001 -g 10001 -M -d /tmp sandbox
USER 10001:10001
