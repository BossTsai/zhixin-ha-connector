FROM alpine:3.23
RUN apk add --no-cache ca-certificates python3 py3-aiohttp py3-cryptography
WORKDIR /opt/feed
COPY paired.py device_id.py license_core.py activate.html activate.js icon.png ./
RUN python3 -B -c "import paired"
ENTRYPOINT ["python3","-B","/opt/feed/paired.py"]
