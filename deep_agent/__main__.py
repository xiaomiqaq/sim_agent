import argparse

import uvicorn

from .api import create_app

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AFSIM Planner Python Agent")
    parser.add_argument("--port", type=int, default=3003)
    args = parser.parse_args()
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, access_log=False)
