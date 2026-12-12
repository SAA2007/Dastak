from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.aws_store import store
from app.seed import ITEMS, OPERATORS, POLICIES, VENDORS, ZONES, build_initial_orders


def main() -> None:
    print("Ensuring AWS DynamoDB tables and S3 bucket in ap-southeast-2...")
    infra = store.ensure_infrastructure()
    print("Infrastructure ready:", infra)
    counts = store.seed_all(ZONES, VENDORS, ITEMS, POLICIES, build_initial_orders(), operators=OPERATORS, reset=False)
    print("Synthetic seed verified:", counts)


if __name__ == "__main__":
    main()
