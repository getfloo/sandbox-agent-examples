FROM node@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    python3=3.11.2-1+b1 r-base-core=4.2.2.20221110-2 \
    && rm -rf /var/lib/apt/lists/*
USER node
WORKDIR /tmp
