# Sandbox: where the agent's shell commands run (self-hosted stand-in for sandbox/).
# Same base image as the course's sandbox/__init__.py, same packages as sandbox/setup.sh.
# Holds NO secrets. Add packages the course adds to sandbox/setup.sh here.
FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN pip install --no-cache-dir --root-user-action=ignore resvg-py==0.5.0 \
    && groupadd --gid 10001 sandbox \
    && useradd --uid 10001 --gid sandbox --home /workspace --shell /bin/bash sandbox \
    && mkdir -p /workspace/designs /workspace/out && chown -R sandbox:sandbox /workspace
COPY --chmod=0444 selfhost/sandbox_server.py /opt/sandbox_server.py
WORKDIR /workspace
USER sandbox
EXPOSE 8080
CMD ["python", "/opt/sandbox_server.py"]
