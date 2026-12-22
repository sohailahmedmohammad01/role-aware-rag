"""Check the running app from the outside, the way a browser uses it. Standard library only.

  python3 tests/smoke.py          sign in, ask, upload a picture, check the roles
  python3 tests/smoke.py again    after a restart: the upload must still be there

Needs DEMO_PASSWORD, and APP_URL if the app isn't on http://localhost:8080.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

APP = os.getenv("APP_URL", "http://localhost:8080")
ROLES = ("employee", "hr", "finance", "engineering")
PARKING = "How much does a parking permit cost?"
SALARY = "What is the pay range for an Engineer II?"


def send(path: str, data: bytes, kind: str, token: str = "") -> tuple[int, dict]:
    headers = {"Content-Type": kind, **({"Authorization": f"Bearer {token}"} if token else {})}
    try:
        with urllib.request.urlopen(urllib.request.Request(APP + path, data, headers), timeout=120) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as error:
        return error.code, {}


def post(path: str, body: dict, token: str = "") -> tuple[int, dict]:
    return send(path, json.dumps(body).encode(), "application/json", token)


def upload(token: str) -> tuple[int, dict]:
    picture = (Path(__file__).parent / "parking.png").read_bytes()
    line = b"--smoke\r\nContent-Disposition: form-data; name="
    body = (
        line + b'"title"\r\n\r\nSmoke Test Parking\r\n'
        + line + b'"roles"\r\n\r\nfinance\r\n'
        + line + b'"file"; filename="parking.png"\r\nContent-Type: image/png\r\n\r\n'
        + picture + b"\r\n--smoke--\r\n"
    )
    return send("/api/documents", body, "multipart/form-data; boundary=smoke", token)


def check(name: str, passed: bool) -> None:
    print("ok  " if passed else "FAIL", name)
    if not passed:
        sys.exit(1)


def wait_until_ready(password: str) -> None:
    """The gateway starts before the RAG service, which loads its models first."""
    for _ in range(90):
        try:
            token = post("/api/login", {"username": "employee", "password": password})[1]["token"]
            if post("/api/ask", {"question": "How many vacation days do I get?"}, token)[0] == 200:
                return
        except (OSError, KeyError, ValueError):
            pass
        time.sleep(2)
    check("the app started within 3 minutes", False)


def main() -> None:
    password = os.environ["DEMO_PASSWORD"]
    wait_until_ready(password)
    tokens = {r: post("/api/login", {"username": r, "password": password})[1]["token"] for r in ROLES}

    def readers(question: str, source: str) -> set[str]:
        return {r for r in ROLES if source in post("/api/ask", {"question": question}, tokens[r])[1]["sources"]}

    if "again" not in sys.argv:
        check("a wrong password is rejected",
              post("/api/login", {"username": "hr", "password": "not-the-password"})[0] == 401)
        check("a question without a token is rejected", post("/api/ask", {"question": SALARY})[0] == 401)
        check("only HR can read the salary bands", readers(SALARY, "hr/salary-bands.md") == {"hr"})
        check("an employee can't upload", upload(tokens["employee"])[0] == 403)
        status, added = upload(tokens["hr"])
        check("HR can upload a picture, and its text is read", (status, added.get("pictures")) == (201, 1))
    check("only finance can read the picture",
          readers(PARKING, "uploads/smoke-test-parking.md") == {"finance"})


if __name__ == "__main__":
    main()
