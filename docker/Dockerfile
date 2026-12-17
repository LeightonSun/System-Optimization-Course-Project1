# Offline BuildKit context made by docker/prepare.sh. No registry access.
FROM scratch
ADD ubuntu-base-24.04.5-base-amd64.tar.gz /
ENV PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
RUN --mount=type=bind,source=packages,target=/packages,ro \
    DEBIAN_FRONTEND=noninteractive TZ=UTC apt-get -qy \
    --no-install-recommends install /packages/*.deb && \
    python3 --version && objdump --version && as --version && ld --version
ENV BOLT_LAB=/opt/data BOLT_TOOLROOT=/opt/tools \
    PYTHONDONTWRITEBYTECODE=1 LC_ALL=C TZ=UTC HOME=/tmp
ADD payload.tar /
COPY course/ /opt/course/
ENV PYTHONPATH=/opt/plots MPLBACKEND=Agg OPENBLAS_NUM_THREADS=1 \
    BOLT_PLOT_FONT=/opt/fonts/wqy-zenhei.ttc MPLCONFIGDIR=/tmp/mpl-cache
WORKDIR /opt/course
ENV BOLT_REPORTS=/reports
RUN mkdir -p /reports && chown 65534:65534 /reports
USER 65534:65534
RUN /opt/tools/official/bin/llvm-bolt --version && \
    /opt/tools/build/bin/llvm-bolt --help | grep -F -- '--inline-hot-leaves' && \
    python3 -B -c "from scripts.verification.bolt import preflight; preflight()" && \
    python3 -B -m unittest scripts.analysis.test_selection && \
    bash test.sh --help && \
    python3 -B -c "from scripts.analysis.plots import theme; theme()" && \
    for f in /opt/data/bin/*/* /opt/data/mpfr/*/gawk; do \
      if ldd "$f" | grep -F 'not found'; then echo "Missing library for $f"; exit 1; fi; \
    done
LABEL org.opencontainers.image.title="LLVM BOLT budgeted hot leaf inlining" \
      org.opencontainers.image.description="x86-64 test data, stock and patched BOLT, offline verification" \
      org.opencontainers.image.version="eee0abf5"
ENTRYPOINT ["/bin/bash", "/opt/course/test.sh"]
CMD ["run"]
