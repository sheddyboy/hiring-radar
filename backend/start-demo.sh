#!/bin/bash
# One container for the free demo: the API and the worker side by side.
# If either stops, the container exits and the host restarts it.
python -m app.worker &
uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers &
wait -n
exit $?
