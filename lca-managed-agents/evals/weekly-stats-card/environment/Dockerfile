FROM python:3.12

# The MDA Harbor adapter copies the compiled agent into /app, installs its
# runtime with pip, and runs sandbox/setup.sh at trial setup. This image only
# supplies the base and the Verifier's test runner.
RUN pip install --no-cache-dir --root-user-action=ignore pytest==8.4.1

WORKDIR /app
