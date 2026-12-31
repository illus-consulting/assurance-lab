FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates git && rm -rf /var/lib/apt/lists/*
ENV ELAN_HOME=/opt/elan PATH=/opt/elan/bin:$PATH
RUN curl -fsSL "https://github.com/leanprover/elan/releases/latest/download/elan-$(uname -m)-unknown-linux-gnu.tar.gz" | tar -xz -C /tmp \
 && /tmp/elan-init -y --no-modify-path --default-toolchain leanprover/lean4:v4.37.1 \
 && rm /tmp/elan-init && lean --version
