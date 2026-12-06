FROM rust:1.90-bookworm AS build
RUN apt-get update && apt-get install -y --no-install-recommends git zlib1g-dev libfontconfig1-dev liblzma-dev
RUN cargo install binwalk --version '=3.1.0' --locked --jobs 2
RUN git init /balong && git -C /balong fetch --depth 1 https://github.com/forth32/balongflash.git bf43faa4b5f60205a7950b8ecee5fe81a3226239 && git -C /balong checkout --detach FETCH_HEAD && make -C /balong -j2

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 libfontconfig1 liblzma5 zlib1g && rm -rf /var/lib/apt/lists/*
COPY --from=build /usr/local/cargo/bin/binwalk /usr/local/bin/binwalk
COPY --from=build /balong/balong_flash /usr/local/bin/balong_flash
USER 65534:65534
