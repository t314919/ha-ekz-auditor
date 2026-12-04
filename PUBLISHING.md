# Publish the first release

The local repository already has a commit on `main`. Run the following from its root with the GitHub CLI installed and authenticated. The commands publish to the personal namespace of the active GitHub CLI account. To use an organization, set `EKZ_GITHUB_OWNER` to that namespace and keep the authenticated user as code owner.

```sh
gh auth status --hostname github.com || gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git --hostname github.com

EKZ_GITHUB_LOGIN="$(gh api --hostname github.com user --jq .login)"
EKZ_GITHUB_OWNER="$EKZ_GITHUB_LOGIN"
EKZ_GITHUB_LOGIN="$EKZ_GITHUB_LOGIN" EKZ_GITHUB_OWNER="$EKZ_GITHUB_OWNER" python3 - <<'PY'
import json
import os
from pathlib import Path

path = Path("custom_components/ekz_audit/manifest.json")
manifest = json.loads(path.read_text())
repo = f"https://github.com/{os.environ['EKZ_GITHUB_OWNER']}/ha-ekz-auditor"
manifest["documentation"] = repo + "#readme"
manifest["issue_tracker"] = repo + "/issues"
manifest["codeowners"] = ["@" + os.environ["EKZ_GITHUB_LOGIN"]]
path.write_text(json.dumps(manifest, indent=2) + "\n")
PY

git add custom_components/ekz_audit/manifest.json
git commit -m "Set public GitHub repository metadata"
gh repo create "$EKZ_GITHUB_OWNER/ha-ekz-auditor" --public --source=. --remote=origin --push \
  --description "Read-only EKZ consumption and Home Assistant statistics audit"
gh repo view "$EKZ_GITHUB_OWNER/ha-ekz-auditor" --json url,visibility
```

The default branch can now be added as a custom HACS repository. After the GitHub Actions run passes, publish the first release:

```sh
gh release create v0.1.0 --target main --title "v0.1.0" --generate-notes
```
