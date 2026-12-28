# Running AudioExtract 2.1

## Windows
In the extracted folder use PowerShell.

    .\setup.bat
    .\start.bat

Open http://127.0.0.1:8765. Use .\stop.bat from another console for a graceful stop. No public listener is required.

## Local Linux
Install Python 3.12 and venv, Node 24, npm and FFmpeg including ffprobe. From the extracted directory run

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    npm ci
    npm run build
    .venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8765

Stop with Ctrl+C. For a local Docker installation with its own volume, use

    docker compose config -q
    docker compose up -d --build
    docker compose ps
    docker compose down

The local container binds the host loopback. Files are under /storage/downloads inside the local volume. Do not use this compose file for public access.

## Private production staging on Ubuntu
This configuration is unverified on Docker. Do not open it publicly until security review and testing are complete. Install Docker Engine and Compose v2 and a host Nginx reverse proxy. Reserve a filesystem with hard quota for Docker storage. Run these commands in the project directory. Replace the example domain in .env with your actual hostname, without scheme or path.

    cp .env.example .env
    nano .env
    docker compose -f compose.production.yml config -q
    docker compose -f compose.production.yml build
    docker compose -f compose.production.yml up -d
    docker compose -f compose.production.yml ps
    curl -fsS http://127.0.0.1:8080/api/ready
    docker compose -f compose.production.yml logs --tail 100
    docker compose -f compose.production.yml down

The last command stops staging. Retain the named media volume. The backend and frontend run under unprivileged users. Only the frontend binds a host port on loopback. Do not expose port 8765. Keep one backend container per host volume. AE_WORKERS controls simultaneous jobs. For multiple Uvicorn workers on the same local disk, use --workers 2 in the backend command and initialize the database with one worker first. Verify queue recovery and contention in staging. PostgreSQL/Redis are not implemented. Use a separate design before horizontal scaling.

## HTTPS and domain
Point the domain A record at the authorized host, and AAAA only if IPv6 is configured. Obtain a valid certificate for that name through an approved provider. Add a server block to host Nginx, replacing the hostname and certificate paths. Require authenticated access at your gateway. Allow only the required HTTPS and restricted administration ports. Forward no client-supplied IP headers unchanged.

    server {
        listen 443 ssl;
        server_name media.example.com;
        ssl_certificate /etc/letsencrypt/live/media.example.com/fullchain.pem;
        ssl_certificate_key /etc/letsencrypt/live/media.example.com/privkey.pem;
        client_max_body_size 8k;
        location / {
            proxy_pass http://127.0.0.1:8080;
            proxy_http_version 1.1;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-Proto https;
            proxy_buffering off;
            proxy_read_timeout 900s;
            proxy_request_buffering off;
            send_timeout 900s;
        }
    }

Validate with sudo nginx -t before sudo systemctl reload nginx. Test cookies, SSE, range responses, quotas, TLS renewal and cleanup on a private staging domain first. Schedule backups of /storage/local.db and the media directory while stopped. Monitor free disk, failed jobs, CPU, outbound traffic and unexpected destinations.

## Manager operations
Persist the entire /storage volume, including partials, SQLite and final files. Stop the prior version when idle before upgrading. Back up the volume first. One local process must own a local database. Hosted dispatch checks for stale worker leases after 120 seconds. A missing worker can leave child processes behind after a hard crash. Terminate orphaned processes before recovery. Verify restart behavior under actual container termination before production.

AE_KBPS limits hosted source transfer speed in KiB/s per job. Zero means unlimited. The supplied example uses 8192 and therefore serial transfers. Set to zero for parallel fragmented sources. AE_SESSION_BYTES reserves one AE_BYTES slot per hosted active, paused, retained failed or retained completed job. The sample reserves six slots. Temporary files and simultaneous merges require additional hard volume quotas. Hosted concurrency reserves one slot for a second browser when possible. Hosted inactive paused and failed records expire at AE_TTL. Nginx limits output to 16 MiB/s per request with buffering disabled. The host proxy must set the real IP, preserve Range and If-Range, and avoid request and response buffering. The inner proxy sees the host proxy address for connection limits. Validate and tune these limits behind your actual authenticated edge.

## Environment
- AE_MODE defaults to local. Only production enables managed settings, secure cookies and durable dispatch. AE_DOMAIN sets the allowed HTTPS hostname.
- AE_DATA is the SQLite and production file root. AE_DOWNLOADS is the initial local output path.
- AE_BYTES limits source transfers and final output. AE_SECONDS caps media duration. AE_TIMEOUT caps job wall time. AE_CACHE is metadata lifetime in seconds.
- AE_RATE limits write requests per IP per minute per process. AE_WORKERS limits active production jobs. The queue holds up to 30 active or pending jobs, four per session.
- AE_TTL is file lifetime in seconds. Default local 0 disables removal. Production requires a positive value and defaults to 86400. History removal does not cancel scheduled expiration.

Start staging with 2 vCPU, 4 GB RAM and at least 20 GB free for the example limits. Allow at least twice the media limit per active job plus retained files and free headroom. Large files consume both inbound source bandwidth and outbound delivery bandwidth. Use quotas independently of application limits. Confirm platform rules and authorization before offering any shared service.
