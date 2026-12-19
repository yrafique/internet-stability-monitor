# All-in-one image: monitor + settings + lanscan + Prometheus + Grafana under supervisord.
# Alpine base so grafana's musl binary and nmap work as in their upstream images.
FROM prom/prometheus:v2.55.1 AS prom
FROM grafana/grafana:11.3.0 AS graf

FROM python:3.13-alpine
RUN apk add --no-cache nmap nmap-scripts tzdata ca-certificates musl-utils \
    && pip install --no-cache-dir "setuptools<81" supervisor==4.2.5

COPY --from=prom /bin/prometheus /bin/prometheus
COPY --from=graf /usr/share/grafana /usr/share/grafana

COPY app/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY config/install_speedtest.py /tmp/
RUN python /tmp/install_speedtest.py

COPY app/ /app/
COPY config/prometheus/ /etc/prometheus/
COPY config/grafana/provisioning /etc/grafana/provisioning
COPY config/supervisord.conf /etc/supervisord.conf
COPY --chmod=755 config/entrypoint.sh /entrypoint.sh

VOLUME /data
EXPOSE 3000 9090 8000 8080 8001
ENTRYPOINT ["/entrypoint.sh"]
