# Local Postgres for ClaimProof: the official postgres:16-alpine image plus the pgvector extension (the policy vector
# store). Same base image as before, so an existing data volume keeps working: rebuild, then restart the container.
FROM postgres:16-alpine
ARG PGVECTOR_VERSION=v0.8.0
RUN apk add --no-cache --virtual .build git build-base \
 && git clone --depth 1 --branch ${PGVECTOR_VERSION} https://github.com/pgvector/pgvector.git /tmp/pgvector \
 && cd /tmp/pgvector && make OPTFLAGS="" with_llvm=no && make install with_llvm=no \
 && cd / && rm -rf /tmp/pgvector && apk del .build
