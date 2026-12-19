#!/bin/bash
# Start the whole project: ./run.sh   Stop it with Ctrl+C.
# Other uses: ./run.sh setup | test | evaluate
set -euo pipefail
cd "$(dirname "$0")"

# Python and uv live inside this folder, so nothing on your system changes.
export UV_PYTHON_INSTALL_DIR="$PWD/.tools/python"
if [ ! -x .tools/uv/bin/uv ]; then
  python3 -m venv .tools/uv
  .tools/uv/bin/pip install --quiet --disable-pip-version-check uv==0.14.0
fi
.tools/uv/bin/uv sync --quiet --locked

if [ ! -f .env ]; then
  (umask 077; sed -e "s/^JWT_SECRET=.*/JWT_SECRET=$(openssl rand -hex 32)/" \
      -e "s/^DEMO_PASSWORD=.*/DEMO_PASSWORD=demo-$(openssl rand -hex 6)/" .env.example > .env)
  echo "Created .env with a random secret and demo password."
fi
set -a; . ./.env; set +a

case "${1:-start}" in
  setup) exit ;;
  test)
    .venv/bin/python -m unittest
    (cd gateway && ./mvnw -q -B verify)
    echo "All tests passed." ;;
  evaluate) .venv/bin/python -m evaluation.run ;;
  start)
    (cd gateway && ./mvnw -q -B -DskipTests package)
    trap 'kill $(jobs -p) 2>/dev/null' EXIT
    .venv/bin/uvicorn rag.api:app --host 127.0.0.1 --port 8000 &
    java -jar gateway/target/gateway.jar &
    until curl -sf http://127.0.0.1:8000/health >/dev/null && curl -sf http://127.0.0.1:8080/ >/dev/null; do
      [ "$(jobs -pr | wc -l)" -eq 2 ] || { echo "A service stopped. See the messages above."; exit 1; }
      sleep 1
    done
    echo; echo "Ready: http://localhost:8080   The password is DEMO_PASSWORD in .env"
    wait ;;
  *) echo "Use: ./run.sh [setup|test|evaluate]"; exit 2 ;;
esac
