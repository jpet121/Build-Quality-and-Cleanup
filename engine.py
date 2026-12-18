from common import issue
from code_checks import inspect_code
from text_checks import inspect_text
from repo_checks import inspect_repository
from contracts import assertion_inventory, contract_reviews
from scope import capture


def assess(root, mode, plan):
    snapshot, identifier, findings = capture(root, mode, plan)
    code_findings, code_stats, assertions = inspect_code(snapshot)
    findings.extend(code_findings)
    text_findings, text_stats = inspect_text(snapshot, code_stats.pop("embedded_docs", []))
    findings.extend(text_findings)
    repo_findings, repo_stats = inspect_repository(snapshot)
    findings.extend(repo_findings)
    stats = {
        "files": len(snapshot["files"]),
        "bytes": sum(item["size"] for item in snapshot["files"]),
        **code_stats, **text_stats, **repo_stats,
    }
    stats["assertions"] = assertion_inventory(snapshot, assertions)
    findings.append(issue(
        "REQ-35", "@project", "substantive change review missing",
        "real simplification with frozen category provenance",
        "Reject cosmetic changes, relocated code, or weakened contracts", status="unverified"))
    findings.extend(contract_reviews(snapshot, stats["assertions"]))
    _, current_id, _ = capture(snapshot["root"], snapshot["mode"], snapshot["configuration"])
    if current_id != identifier:
        findings.append(
            issue(
                "REQ-31",
                "@project",
                current_id,
                identifier,
                "Source/configuration/index changed during analysis", status="unverified",


            )
        )
    return snapshot, identifier, findings, stats
