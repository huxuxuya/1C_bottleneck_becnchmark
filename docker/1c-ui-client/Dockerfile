# Separate UI runner based on the matching ARM64 thin-client image.
# This image intentionally does not reuse the ibcmd runner, whose architecture
# and installed packages can differ from the licensed GUI client runtime.
ARG BASE_IMAGE=cluster-lic-client:8.5.1.1529-arm64
FROM ${BASE_IMAGE}

USER root
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    openbox \
    python3 \
    scrot \
    && rm -rf /var/lib/apt/lists/*

# Some supported client runtime bases (including the project ARM64 image) do
# not define the non-root account used by the UI screenshot runner.
RUN if ! getent passwd onec >/dev/null; then \
      if ! getent group onec >/dev/null; then groupadd --system onec; fi; \
      useradd --system --gid onec --create-home --home-dir /home/onec \
        --shell /bin/bash onec; \
    fi

USER onec
