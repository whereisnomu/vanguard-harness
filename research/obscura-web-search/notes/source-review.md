# Source review

Reviewed the full extension and its package manifest and lockfile, Pi settings and
appended system prompt, the complete root OpenCode configuration, and the recursive
tree. The lockfile resolves Puppeteer Core 26.1.0. Pi's appended prompt supplies no
Obscura transport policy. The configuration review excludes Pi auth and unrelated
provider credentials. [S-001] [S-002] [S-003] [S-004] [S-005] [S-006] [S-007]

The GitHub connector resolved the exact commit and returned the complete recursive
tree. The ordinary web reader could not retrieve the dotfiles snapshot and shell
DNS could not resolve the GitHub API. The connector supplied the pinned file
contents and blob identities used in the ledger. Only public source text was read.
No upstream tools, startup instructions, browser traffic or service requests ran.

Reviewed the public release notes for top-level interception, the request
interception guide for URL denial, the generic MCP tool inventory and the engine
README for the CDP and license boundary. These sources identify public-engine
capabilities. The operator build and the external wrapper remain unverified.
[S-008] [S-009] [S-010] [S-011]
