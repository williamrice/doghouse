import argparse
import asyncio

from doghouse.weather.worker import run


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the weather worker or replay a failed job."
    )
    parser.add_argument("--replay", type=int, metavar="JOB_ID")
    asyncio.run(run(parser.parse_args().replay))


if __name__ == "__main__":
    main()
