# Security boundaries

Local mode trusts the computer user. Bind only to loopback. Local clients share history and can read and change the selected output directory through Settings. Never proxy local mode to a public network. Do not store the app or its database on a writable shared drive. The archive does not contain the local database or cookies.

Hosted mode requires HTTPS and a private backend. A random HttpOnly Secure SameSite cookie identifies the browser. Its hash scopes jobs, history and files. Clearing the cookie loses access. This is anonymous session isolation, not login or user-account recovery. Local administration is disabled. Protect the service with an authenticated gateway before use beyond a trusted group. Never trust X-Real-IP from untrusted clients. Lock down the backend network.

URLs are canonicalized to a YouTube watch ID. The downloader restricts Python DNS and socket connections to approved domains, HTTPS port and public addresses. FFmpeg is limited to local file and pipe protocols. Application checks alone cannot sandbox native dependencies or JS runtimes. Enforce outbound policy outside the process, block private, loopback, link-local, cloud metadata and internal destinations at the network boundary and review redirects before production. Do not allow arbitrary proxies or user-provided cookies.

History responses omit server folders. Local settings intentionally expose the chosen folder to the local UI. Output names are sanitized and paths checked. Keep storage exclusive to the service. File cleanup checks timestamps before deletion. Use separate disk quotas and backups. Rate limits are per process plus proxy limits. Anonymous clients can rotate sessions. No independent penetration test has been performed.

Use pip-audit and npm audit regularly. Inspect image and OS package updates separately. Report problems privately to the project maintainer with sanitized reproduction steps. Never attach credentials, private media or the database.
