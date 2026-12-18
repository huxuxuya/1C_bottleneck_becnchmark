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

USER onec
