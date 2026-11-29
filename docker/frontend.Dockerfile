# =============================================================================
# Frontend container image: Mandi-to-Market React dashboard
# -----------------------------------------------------------------------------
# What it builds : the "mandi-frontend" image that will run as Pods in Amazon EKS
#                  (stored in AWS ECR repository "mandi-frontend").
# Build context  : the REPOSITORY ROOT ("."), because the build needs two folders:
#                  app/frontend (React code) and docker/frontend-nginx.conf (web-server
#                  settings). frontend.Dockerfile.dockerignore lets only those in.
# Build command  : docker build -f docker/frontend.Dockerfile -t mandi-frontend:local .
#                  (run from the repository root)
# Run locally    : docker run --rm -p 8080:8080 mandi-frontend:local
#                  then open http://localhost:8080
#
# Multi-stage build (two FROM lines):
#   Stage 1 "build" : uses Node.js to turn the React source code into plain static
#                     files (HTML, CSS, JavaScript) in the dist/ folder.
#   Stage 2 (final) : uses NGINX to serve only those static files.
# The final image contains NO Node.js, NO source code and NO node_modules, only the
# built website and a small web server, so it is much smaller and safer.
# =============================================================================

# -----------------------------------------------------------------------------
# STAGE 1: build the React app
# Official Node.js 22 image on Alpine Linux (small). Exact version pinned so every
# build gives the same result. Vite 5 needs Node 18 or newer.
# -----------------------------------------------------------------------------
FROM node:22.23.5-alpine AS build

WORKDIR /app

# Copy only the dependency lists first. Docker caches the next (slow) step and
# reuses it when only the source code changes, not the dependencies.
COPY app/frontend/package.json app/frontend/package-lock.json ./

# "npm ci" installs exactly the versions written in package-lock.json (clean,
# repeatable install), unlike "npm install" which may pick newer versions.
RUN npm ci

# Now copy the frontend source code and configuration (node_modules and old dist/
# are excluded by frontend.Dockerfile.dockerignore) and create the production
# build in /app/dist.
COPY app/frontend/ ./
RUN npm run build

# -----------------------------------------------------------------------------
# STAGE 2: serve the built files with NGINX
# "nginx-unprivileged" is the official NGINX image variant that runs as a normal
# user (uid 101) instead of root and listens on port 8080 (ports below 1024 need
# root). It keeps its temporary files in /tmp, so the container can run with a
# read-only filesystem in Kubernetes.
# -----------------------------------------------------------------------------
FROM nginxinc/nginx-unprivileged:1.30.6-alpine

# Our web-server settings (serves the React app, sends unknown paths to
# index.html, health check at /healthz). Replaces the default NGINX site.
COPY docker/frontend-nginx.conf /etc/nginx/conf.d/default.conf

# Copy ONLY the finished website from stage 1. Everything else from stage 1
# (Node.js, node_modules, source code) is left behind.
COPY --from=build /app/dist /usr/share/nginx/html

# Documents the port NGINX listens on. The Kubernetes frontend Service will send
# traffic to this port; the Ingress sends "/" requests to that Service.
EXPOSE 8080

# Docker / Docker Compose health check: the container is "healthy" while NGINX
# answers /healthz. (Kubernetes will use its own probes on the same URL.)
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1

# No CMD needed: the NGINX base image already starts "nginx -g 'daemon off;'"
# in the foreground, which is what a container needs.
