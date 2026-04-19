from app import create_app
from app.services.compliance_service import ComplianceService


def main():
    app = create_app()
    with app.app_context():
        result = ComplianceService.repair_legacy_points(auto_enable_when_all_disabled=True)
        print("repair_done")
        print(f"total={result['total']}")
        print(f"changed={result['changed']}")
        print(f"enabled_total={result['enabled_total']}")
        print("procurement_mappings=")
        if result["procurement_mappings"]:
            for source, target in result["procurement_mappings"].items():
                print(f"  {source} -> {target}")
        else:
            print("  (none)")
        print("unknown_procurement_values=")
        if result["unknown_procurement_values"]:
            for item in result["unknown_procurement_values"]:
                print(f"  point_code={item.get('point_code') or '-'} raw_value={item.get('raw_value')}")
        else:
            print("  (none)")


if __name__ == "__main__":
    main()
