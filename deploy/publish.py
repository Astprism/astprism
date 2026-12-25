# -*- coding: utf-8 -*-
"""One-shot publish helper for GitHub Pages.

Usage (PowerShell):
    $env:GITHUB_TOKEN = "github_pat_xxx"
    python deploy/publish.py --repo astprism

The token is read from the environment and is never written to disk.
It needs permission to write repository contents and workflows, and to
configure Pages. Creating a new repository additionally needs permission
to create repositories under the account. A classic token with
repo + workflow scopes works; a fine-grained token needs:
  Contents: read and write
  Workflows: read and write
  Pages: read and write
  Actions: read and write
  Administration: read and write (only if you want the script to create the repo)
"""
import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.github.com"
EXCLUDE_NAMES = {".DS_Store", "Thumbs.db", "collect.log", "run.out", "run2.out"}


def _is_rate_limit(code, text):
    lower = text.lower()
    return code == 429 or (code == 403 and ("rate limit" in lower or "abuse detection" in lower))


def _retry_delay(error, attempt, rate_limited):
    headers = error.headers or {}
    try:
        if headers.get("Retry-After"):
            return max(1.0, min(float(headers["Retry-After"]), 900.0))
        if headers.get("X-RateLimit-Remaining") == "0" and headers.get("X-RateLimit-Reset"):
            return max(1.0, min(int(headers["X-RateLimit-Reset"]) - time.time() + 1, 900.0))
    except (TypeError, ValueError):
        pass
    if rate_limited:
        # GitHub asks clients to wait at least one minute after a secondary limit.
        return min(60.0 * (2 ** attempt), 300.0)
    return 2.0 * (attempt + 1)


def request(method, path, token, data=None, retries=3, timeout=40):
    body = None
    if data is not None:
        # Keep non-ASCII text compact: the tree payload is several MiB of JSON.
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "liaowang-publisher",
        "Content-Type": "application/json",
    }
    for attempt in range(retries):
        try:
            req = urllib.request.Request(API + path, data=body, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            rate_limited = _is_rate_limit(e.code, text)
            transient = e.code in (408, 429, 500, 502, 503, 504) or rate_limited
            if transient and attempt < retries - 1:
                delay = _retry_delay(e, attempt, rate_limited)
                label = "GitHub 接口限流" if rate_limited else "GitHub 服务暂时不可用"
                print("  %s（HTTP %s），%.0f 秒后自动重试（第 %d/%d 次）…" % (
                    label, e.code, delay, attempt + 2, retries), flush=True)
                time.sleep(delay)
                continue
            raise RuntimeError("GitHub %s %s -> HTTP %s %s" % (method, path, e.code, text[:1200])) from None
        except Exception as e:
            if attempt < retries - 1:
                delay = 1.5 * (attempt + 1)
                print("  网络请求暂时失败（%s），%.1f 秒后重试…" % (e, delay), flush=True)
                time.sleep(delay)
                continue
            raise
    raise RuntimeError("unreachable")


def collect_files():
    files = []
    for base, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in {"_work", ".git", "__pycache__"}]
        for name in names:
            if name in EXCLUDE_NAMES or name.endswith(".pyc"):
                continue
            full = os.path.join(base, name)
            rel = os.path.relpath(full, ROOT).replace(os.sep, "/")
            if rel in ("data/run.out", "data/run2.out", "data/collect.log"):
                continue
            files.append((rel, full))
    return sorted(files)


def build_inline_entries(files):
    """Read every file as UTF-8 for GitHub's batched Git Trees API.

    Inline tree content replaces hundreds of separate blob-creation requests,
    each of which counts against GitHub's secondary rate limits.
    """
    entries = []
    total_bytes = 0
    for rel, full in files:
        with open(full, "rb") as f:
            raw = f.read()
        total_bytes += len(raw)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as e:
            raise RuntimeError("文件不是 UTF-8 文本，无法使用批量提交：%s（%s）" % (rel, e)) from None
        entries.append({"path": rel, "mode": "100644", "type": "blob", "content": text})
    print("  已读取 %d 个文件，共 %.2f MiB 原始内容。" % (len(files), total_bytes / 1048576.0))
    return entries


def upload_blobs_individually(files, token, repo_path):
    """Fallback for an unexpectedly large tree request: upload with paced retries."""
    entries = []
    for i, (rel, full) in enumerate(files, 1):
        with open(full, "rb") as f:
            raw = f.read()
        blob = request("POST", repo_path + "/git/blobs", token, {
            "content": base64.b64encode(raw).decode("ascii"),
            "encoding": "base64",
        }, retries=5, timeout=90)
        entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        if i % 10 == 0 or i == len(files):
            print("  已上传", i, "/", len(files), flush=True)
        time.sleep(0.2)
    return entries


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default="astprism", help="repository name")
    parser.add_argument("--owner", default="", help="GitHub username (skips the /user call; recommended for fine-grained tokens)")
    parser.add_argument("--private", action="store_true", help="create a private repository (GitHub Pages on free plans requires public)")
    parser.add_argument("--skip-pages", action="store_true")
    parser.add_argument("--skip-workflow", action="store_true")
    args = parser.parse_args()
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip().strip('"').strip("'")
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    token = "".join(token.split())
    if not token:
        print("缺少令牌。请重新运行脚本并粘贴 GitHub 令牌。")
        return 2
    if not token.startswith(("ghp_", "github_pat_", "gho_", "ghu_", "ghs_", "ghr_")) or len(token) < 20:
        print("令牌格式看起来不正确：GitHub 个人访问令牌通常以 ghp_ 或 github_pat_ 开头。")
        print("请到 GitHub → Settings → Developer settings → Personal access tokens 重新生成，并用复制按钮完整复制（不要带引号或空格）。")
        return 2
    owner = (args.owner or os.environ.get("GITHUB_OWNER") or "").strip().lstrip("@")
    if not owner:
        me = request("GET", "/user", token)
        owner = me["login"]
    repo = args.repo
    print("账号：", owner, "仓库：", repo)

    repo_path = "/repos/%s/%s" % (owner, repo)
    try:
        info = request("GET", repo_path, token)
    except RuntimeError as e:
        if "HTTP 404" not in str(e):
            raise
        print("仓库不存在，正在尝试创建 public 仓库 %s/%s …" % (owner, repo))
        info = request("POST", "/user/repos", token, {
            "name": repo,
            "private": bool(args.private),
            "auto_init": True,
            "description": "AstPrism · 辽宁省招聘公告监测（静态站 + GitHub Actions 定时更新）",
        })
        time.sleep(1.5)
    if info.get("private"):
        print("警告：这个仓库目前是 Private。免费 GitHub Pages 需要 Public 仓库；请到 Settings → General → Danger Zone 改成 Public。")
    branch = info.get("default_branch") or "main"

    try:
        ref = request("GET", repo_path + "/git/ref/heads/" + branch, token)
    except RuntimeError:
        print("仓库为空，先创建初始 README。")
        request("PUT", repo_path + "/contents/README.md", token, {
            "message": "chore: initialize repository",
            "content": base64.b64encode("辽望 · 辽宁省招聘公告监测\n".encode("utf-8")).decode("ascii"),
            "branch": branch,
        })
        time.sleep(1)
        ref = request("GET", repo_path + "/git/ref/heads/" + branch, token)
    commit_sha = ref["object"]["sha"]
    commit = request("GET", repo_path + "/git/commits/" + commit_sha, token)
    base_tree = commit["tree"]["sha"]

    files = collect_files()
    print("准备上传", len(files), "个文件…")
    entries = build_inline_entries(files)
    print("正在批量提交（1 次请求创建文件树）…", flush=True)
    try:
        tree = request("POST", repo_path + "/git/trees", token, {"base_tree": base_tree, "tree": entries}, retries=5, timeout=180)
    except RuntimeError as e:
        msg = str(e)
        if not any(("HTTP %s" % code) in msg for code in (400, 413, 422)):
            raise
        print("GitHub 不接受这次批量提交（%s），改为逐个限速上传…" % msg[:200], flush=True)
        entries = upload_blobs_individually(files, token, repo_path)
        tree = request("POST", repo_path + "/git/trees", token, {"base_tree": base_tree, "tree": entries}, retries=5, timeout=90)
    print("已创建文件树，共", len(entries), "个文件。")
    new_commit = request("POST", repo_path + "/git/commits", token, {
        "message": "feat: 发布辽望招聘公告监测站",
        "tree": tree["sha"],
        "parents": [commit_sha],
    })
    request("PATCH", repo_path + "/git/refs/heads/" + branch, token, {"sha": new_commit["sha"], "force": False})
    print("已推送，提交：", new_commit["sha"][:10])

    if not args.skip_pages:
        try:
            request("GET", repo_path + "/pages", token)
            request("PUT", repo_path + "/pages", token, {"build_type": "workflow"})
        except RuntimeError as e:
            if "HTTP 404" in str(e):
                request("POST", repo_path + "/pages", token, {"build_type": "workflow"})
            elif "HTTP 409" in str(e):
                request("PUT", repo_path + "/pages", token, {"build_type": "workflow"})
            else:
                print("设置 Pages 时遇到问题：", str(e)[:300])
        print("Pages 已设置为 GitHub Actions 构建。")
        print("仓库设置中请确认：Settings → Pages → Build and deployment → Source = GitHub Actions。")

    if not args.skip_workflow:
        try:
            request("POST", repo_path + "/actions/workflows/update.yml/dispatches", token, {"ref": branch})
            print("已触发首次更新工作流。")
        except RuntimeError as e:
            print("无法触发工作流（可能需要 Actions: write 权限，或首次运行需在 Actions 页手动点击 Run workflow）：", str(e)[:300])

    print("站点地址（首次部署需等待 Actions 完成后生效）：")
    print("  https://%s.github.io/%s/" % (owner, repo))
    print("如需自定义域名，请在 GitHub Pages 设置里绑定 astprism.com 并配置 DNS（可选）。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        msg = str(e)
        print("\n发布失败：", msg)
        if "HTTP 401" in msg:
            print("原因：GitHub 认为令牌无效（Bad credentials）。")
            print("请确认：令牌未过期、复制完整、账号与仓库一致；建议重新生成一个 Fine-grained token 后立即使用。")
            print("Fine-grained token 需要包含：Contents、Workflows、Pages、Actions 的读写权限，并在 Repository access 里选中 astprism。")
        elif "HTTP 404" in msg:
            print("原因：仓库或资源不存在。请确认 GitHub 用户名和仓库名 astprism 是否正确，仓库是否为 Public。")
        elif "HTTP 403" in msg or "HTTP 429" in msg:
            if "rate limit" in msg.lower() or "abuse detection" in msg.lower() or "HTTP 429" in msg:
                print("原因：GitHub 接口仍在限流（自动等待重试后仍未成功）。请过几分钟再运行；不要连续反复重试。")
                print("提示：新版脚本会把所有文件合并为一次批量提交，避免逐文件上传再次触发限流。")
            else:
                print("原因：令牌缺少所需权限。请检查令牌的 Repository access 和 Contents/Workflows/Pages/Actions 权限。")
        else:
            print("请把上面的报错内容截图发给我。")
        sys.exit(1)
