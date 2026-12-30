"""CLI: sync local gateway-config DB to the APISIX Admin API."""
import argparse

import app.db as db
import app.gateway as gateway


def main():
    parser = argparse.ArgumentParser(description="gateway-config CLI")
    parser.add_argument("command", choices=["sync"])
    parser.add_argument("--prune", action="store_true", help="delete gateway objects not in local DB")
    args = parser.parse_args()

    db.init_db()
    state = db.list_state()
    result = gateway.sync(gateway.AdminClient(), state, prune=args.prune)
    print(result)
    if result["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
