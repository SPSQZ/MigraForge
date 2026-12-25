FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /workspace
RUN pip install --no-cache-dir --quiet numpy==2.2.6 \
    && groupadd -g 10001 sandbox && useradd -u 10001 -g 10001 -m -d /tmp sandbox
USER 10001:10001
