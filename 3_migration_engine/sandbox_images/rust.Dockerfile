FROM rust:1.83-slim
ENV HOME=/tmp \
    RUSTUP_HOME=/usr/local/rustup \
    CARGO_HOME=/usr/local/cargo \
    CARGO_NET_OFFLINE=true \
    CARGO_INCREMENTAL=0 \
    PATH=/usr/local/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WORKDIR /workspace
RUN mkdir -p /opt/cargo-prefetch/src && cd /opt/cargo-prefetch \
    && printf '[package]\nname = "prefetch"\nversion = "0.1.0"\nedition = "2021"\n\n[dependencies]\nndarray = "0.16.1"\n' > Cargo.toml \
    && echo 'fn main() {}' > src/main.rs \
    && CARGO_NET_OFFLINE=false cargo fetch \
    && chmod -R a+rwX /usr/local/cargo \
    && groupadd -g 10001 sandbox && useradd -u 10001 -g 10001 -M -d /tmp sandbox
USER 10001:10001
