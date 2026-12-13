"""Exercise the documented project verifier against synthetic GitHub readback."""

from contextlib import redirect_stdout
from importlib import import_module
from io import StringIO
import json
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts" / "github"


def read_snapshot(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def connection(rows):
    return {"nodes": rows}


def page(rows, offset, size):
    end = offset + size
    return {
        "nodes": rows[offset:end],
        "pageInfo": {"hasNextPage": end < len(rows), "endCursor": str(end)},
    }


def view_readback(spec):
    def fields(names):
        return connection([{"name": name} for name in names])

    return {
        "name": spec["name"],
        "layout": spec["layout"],
        "filter": spec["filter"],
        "configuration": {"visibleFields": fields(spec["visible_fields"])},
        "groupByFields": fields(spec["group_by"]),
        "verticalGroupByFields": fields(spec["vertical_group_by"]),
        "sortByFields": connection([
            {"field": {"name": name}, "direction": direction.upper()}
            for name, direction in spec["sort_by"]
        ]),
    }


class SyntheticProjectReadback:
    def __init__(self, verifier, manifest):
        plan, children = verifier.load_plan(ROOT)
        records = manifest["issues"]
        issue_ids = {key: f"synthetic-issue-{key}" for key in records}
        self.relationships = {
            issue_ids[key]: {
                "id": issue_ids[key],
                "parent": {"id": issue_ids[record["parent"]]} if record["parent"] else None,
                "subIssuesSummary": {"total": len(record["children"])},
                "blockedBy": page([{"id": issue_ids[dep]} for dep in record["dependencies"]], 0, 100),
            }
            for key, record in records.items()
        }
        links = {key: {"html_url": record["url"]} for key, record in records.items()}
        self.issues = [
            {
                **links[key],
                "number": record["number"],
                "node_id": issue_ids[key],
                "title": f"{key} — {plan[key]['title']}",
                "body": verifier.body(plan[key], children[key], links, "main"),
                "state_reason": None,
                "labels": [{"name": label} for label in record["labels"]],
                "milestone": {"title": record["milestone"]},
            }
            for key, record in records.items()
        ]
        self.items = [
            {
                "id": f"synthetic-item-{key}",
                "fullDatabaseId": record["number"],
                "content": {
                    "number": record["number"],
                    "repository": {"nameWithOwner": manifest["repository"]},
                },
                "fieldValues": connection([
                    {"field": {"name": name}, "name": value}
                    for name, value in record["project_fields"].items()
                ]),
            }
            for key, record in records.items() if record["project_item_id"]
        ]
        self.project = {
            "id": "synthetic-project",
            "number": 1,
            "title": manifest["project"]["title"],
            "url": "https://example.invalid/projects/uad",
            "closed": False,
            "fields": connection([
                {"name": spec["name"], "dataType": spec["type"], "options": spec["options"]}
                for spec in read_snapshot("project/project-fields.yaml")["fields"]
            ]),
            "views": connection([
                view_readback(spec) for spec in read_snapshot("project/project-views.yaml")["views"]
            ]),
        }
        repo = verifier.REPO
        published_paths = [
            "README.md", "AGENTS.md", "SECURITY.md", "CONTRIBUTING.md", "LICENSE",
            "project/manifest.yaml", "docs/architecture/three-collections.md",
            "docs/release/roadmap.md", "scripts/github/bootstrap_project.py",
            "scripts/github/verify_project.py", "scripts/github/export_project.py",
            ".github/workflows/verify-planning.yml",
        ]
        published_paths.extend(record["agent_prompt"] for record in records.values())
        self.responses = {
            repo: {"node_id": "synthetic-repository", "html_url": "https://example.invalid/uad"},
            f"{repo}/git/ref/heads/main": {"object": {"sha": "synthetic-main"}},
            f"{repo}/git/trees/synthetic-main": {
                "truncated": False,
                "tree": [
                    {"path": path, "type": "blob"}
                    for path in published_paths if (ROOT / path).is_file()
                ],
            },
        }
        self.paginated_responses = {
            f"{repo}/issues": self.issues,
            f"{repo}/labels": [{"name": label} for label in verifier.LABELS],
            f"{repo}/milestones": [{"title": title} for title, _ in verifier.MILESTONES],
            f"orgs/{verifier.OWNER}/issue-types": [],
        }

    def request(self, method, path, data=None, *, read_only=False, **_options):
        if path == "graphql":
            query = data["query"]
            if method != "POST" or not read_only or not query.startswith("query"):
                raise AssertionError("Expected a read-only GraphQL query")
            return {"data": self.graphql(query, data["variables"])}, {}
        if method != "GET":
            raise AssertionError(f"Unexpected fixture method {method}")
        endpoint, _, query = path.partition("?")
        if endpoint in self.paginated_responses:
            params = parse_qs(query)
            size = int(params["per_page"][0])
            offset = (int(params["page"][0]) - 1) * size
            response = page(self.paginated_responses[endpoint], offset, size)
            headers = {"Link": 'rel="next"'} if response["pageInfo"]["hasNextPage"] else {}
            return response["nodes"], headers
        return self.responses[endpoint], {}

    def graphql(self, query, variables):
        if "projectsV2(first:" in query:
            return {"organization": {
                "id": "synthetic-organization", "projectsV2": page([self.project], 0, 100),
            }}
        if "projectV2(number:" in query:
            return {"organization": {"projectV2": self.project}}
        if "nodes(ids:" in query:
            return {"nodes": [self.relationships[node_id] for node_id in variables["ids"]]}
        if "items(first:" in query:
            item_page = page(self.items, int(variables["cursor"] or 0), 50)
            return {"node": {"items": item_page}}
        raise AssertionError("Unexpected synthetic GraphQL query")


class VerifyProjectEntrypointTest(unittest.TestCase):
    def test_verifier_default_mode_reads_the_pinned_plan(self):
        manifest = read_snapshot("project/manifest.yaml")
        script = SCRIPTS / "verify_project.py"
        stdout = StringIO()
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            for name in ("bootstrap_project", "github_client", "issue_plan", "project_config", "taxonomy"):
                sys.modules.pop(name, None)
            verifier = import_module("bootstrap_project")
            readback = SyntheticProjectReadback(verifier, manifest)
            with (
                patch.object(verifier.GitHub, "__init__", return_value=None),
                patch.object(verifier.GitHub, "request", side_effect=readback.request),
                patch.object(sys, "argv", [str(script)]),
                redirect_stdout(stdout),
            ):
                runpy.run_path(str(script), run_name="__main__")

        result = json.loads(stdout.getvalue())
        records = manifest["issues"].values()
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["project"], readback.project["url"])
        self.assertEqual(result["planned"], manifest["planned_issue_count"])
        self.assertEqual(result["project_items"], manifest["planned_issue_count"])
        self.assertEqual(result["relationships"], sum(bool(record["parent"]) for record in records))
        self.assertEqual(result["dependencies"], sum(len(record["dependencies"]) for record in records))
