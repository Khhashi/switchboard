"""GitHub REST API integration (fixed host api.github.com)."""

from __future__ import annotations

from typing import Any, Literal
from urllib.parse import quote

from pydantic import BaseModel, Field

from app.tools.base import CredentialField, Integration, Tool, ToolContext, check_response

API = "https://api.github.com"
OWNER = r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$"
REPO = r"^[A-Za-z0-9._-]{1,100}$"


def _client(ctx: ToolContext):  # type: ignore[no-untyped-def]
    return ctx.client(
        API,
        {
            "Authorization": f"Bearer {ctx.credentials['token']}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )


def _path(owner: str, repo: str) -> str:
    return f"/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"


class ListIssuesInput(BaseModel):
    owner: str = Field(pattern=OWNER, description="Repository owner (user or organization)")
    repo: str = Field(pattern=REPO, description="Repository name")
    state: Literal["open", "closed", "all"] = "open"
    labels: str | None = Field(None, max_length=200, description="Comma-separated label names")
    limit: int = Field(10, ge=1, le=50)


def list_issues(ctx: ToolContext, a: ListIssuesInput) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"state": a.state, "per_page": a.limit}
    if a.labels:
        params["labels"] = a.labels
    with _client(ctx) as c:
        data = check_response(c.get(f"{_path(a.owner, a.repo)}/issues", params=params), "GitHub")
    return [
        {
            "number": i["number"],
            "title": i["title"],
            "state": i["state"],
            "author": (i.get("user") or {}).get("login"),
            "labels": [lb["name"] for lb in i.get("labels", [])],
            "comments": i.get("comments", 0),
            "url": i["html_url"],
            "is_pull_request": "pull_request" in i,
        }
        for i in data
    ]


class GetIssueInput(BaseModel):
    owner: str = Field(pattern=OWNER)
    repo: str = Field(pattern=REPO)
    number: int = Field(ge=1)


def get_issue(ctx: ToolContext, a: GetIssueInput) -> dict[str, Any]:
    with _client(ctx) as c:
        i = check_response(c.get(f"{_path(a.owner, a.repo)}/issues/{a.number}"), "GitHub")
    return {
        "number": i["number"],
        "title": i["title"],
        "state": i["state"],
        "body": (i.get("body") or "")[:6000],
        "author": (i.get("user") or {}).get("login"),
        "url": i["html_url"],
    }


class SearchReposInput(BaseModel):
    query: str = Field(min_length=1, max_length=200, description="GitHub search query, e.g. 'fastapi language:python stars:>1000'")
    limit: int = Field(5, ge=1, le=20)


def search_repositories(ctx: ToolContext, a: SearchReposInput) -> list[dict[str, Any]]:
    with _client(ctx) as c:
        data = check_response(c.get("/search/repositories", params={"q": a.query, "per_page": a.limit}), "GitHub")
    return [
        {
            "full_name": r["full_name"],
            "description": r.get("description"),
            "stars": r.get("stargazers_count"),
            "language": r.get("language"),
            "url": r["html_url"],
        }
        for r in data.get("items", [])
    ]


class CreateIssueInput(BaseModel):
    owner: str = Field(pattern=OWNER)
    repo: str = Field(pattern=REPO)
    title: str = Field(min_length=1, max_length=256)
    body: str = Field("", max_length=10_000)
    labels: list[str] = Field(default_factory=list, max_length=10)


def create_issue(ctx: ToolContext, a: CreateIssueInput) -> dict[str, Any]:
    with _client(ctx) as c:
        i = check_response(
            c.post(f"{_path(a.owner, a.repo)}/issues", json={"title": a.title, "body": a.body, "labels": a.labels}), "GitHub"
        )
    return {"number": i["number"], "url": i["html_url"], "title": i["title"]}


class CommentInput(BaseModel):
    owner: str = Field(pattern=OWNER)
    repo: str = Field(pattern=REPO)
    number: int = Field(ge=1)
    body: str = Field(min_length=1, max_length=10_000)


def comment_on_issue(ctx: ToolContext, a: CommentInput) -> dict[str, Any]:
    with _client(ctx) as c:
        r = check_response(c.post(f"{_path(a.owner, a.repo)}/issues/{a.number}/comments", json={"body": a.body}), "GitHub")
    return {"id": r["id"], "url": r["html_url"]}


def verify(ctx: ToolContext) -> str:
    with _client(ctx) as c:
        user = check_response(c.get("/user"), "GitHub")
    return f"@{user.get('login')}"


GITHUB = Integration(
    id="github",
    name="GitHub",
    description="Read and create issues, comment, and search repositories.",
    credential_fields=[
        CredentialField(
            "token",
            "Personal access token",
            placeholder="github_pat_…",
            help="Fine-grained token. Grant Issues: read (and write only if agents may create issues).",
        )
    ],
    docs_url="https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens",
    tools=[
        Tool("github_list_issues", "List issues in a GitHub repository.", ListIssuesInput, list_issues),
        Tool("github_get_issue", "Get one GitHub issue including its body.", GetIssueInput, get_issue),
        Tool("github_search_repositories", "Search public GitHub repositories.", SearchReposInput, search_repositories),
        Tool("github_create_issue", "Create a new issue in a GitHub repository.", CreateIssueInput, create_issue, writes=True),
        Tool("github_comment_on_issue", "Add a comment to a GitHub issue or pull request.", CommentInput, comment_on_issue, writes=True),
    ],
    verify=verify,
)
