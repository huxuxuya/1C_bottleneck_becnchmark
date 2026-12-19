FROM debian:12-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install --no-install-recommends -y \
        binutils \
        build-essential \
        ca-certificates \
        clang \
        cmake \
        curl \
        file \
        g++-aarch64-linux-gnu \
        g++-i686-linux-gnu \
        g++-mingw-w64-i686 \
        g++-mingw-w64-x86-64 \
        g++-x86-64-linux-gnu \
        lld \
        uuid-dev \
        ninja-build \
        python3 \
    && rm -rf /var/lib/apt/lists/*

ARG XWIN_VERSION=0.6.5
RUN arch="$(uname -m)" \
    && case "$arch" in \
        x86_64) xwin_arch="x86_64-unknown-linux-musl" ;; \
        aarch64|arm64) xwin_arch="aarch64-unknown-linux-musl" ;; \
        *) echo "Unsupported arch: $arch" >&2; exit 1 ;; \
    esac \
    && curl -fsSL "https://github.com/Jake-Shadle/xwin/releases/download/${XWIN_VERSION}/xwin-${XWIN_VERSION}-${xwin_arch}.tar.gz" \
        | tar -xz --strip-components=1 -C /usr/local/bin "xwin-${XWIN_VERSION}-${xwin_arch}/xwin" \
    && xwin --accept-license --sdk-version 10.0.22621 splat --output /opt/xwin \
    && rm -rf /root/.cache

RUN apt-get update \
    && apt-get install --no-install-recommends -y gnupg \
    && curl -fsSL https://apt.llvm.org/llvm-snapshot.gpg.key | gpg --dearmor -o /usr/share/keyrings/llvm.gpg \
    && echo "deb [signed-by=/usr/share/keyrings/llvm.gpg] http://apt.llvm.org/bookworm/ llvm-toolchain-bookworm-19 main" > /etc/apt/sources.list.d/llvm.list \
    && apt-get update \
    && apt-get install --no-install-recommends -y clang-19 lld-19 llvm-19 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace
CMD ["/bin/bash"]
