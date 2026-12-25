FROM postgres:16-alpine
COPY report.sh /report.sh
USER postgres
ENTRYPOINT ["/bin/sh", "/report.sh"]
