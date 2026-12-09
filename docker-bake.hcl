# Build definitions for all ARIA images, shared by local builds and CI.
#
#   docker buildx bake -f docker-bake.hcl                # all images, both platforms
#   docker buildx bake -f docker-bake.hcl --load trader  # load one into local Docker
#   TAG=<sha> LATEST=true REGISTRY=ghcr.io/temi-ilori \
#     docker buildx bake -f docker-bake.hcl --push       # what CI does on main
#
# Always pass -f docker-bake.hcl: without it, bake also merges in
# docker-compose.yml.
#
# Every image is multi-platform: one tag holding linux/amd64 (most cloud
# servers) and linux/arm64 (Apple Silicon, AWS Graviton). Each machine pulls
# the variant that matches its CPU.

variable "REGISTRY" {
  # Empty for local builds -> "aria-dashboard:local".
  default = ""
}

variable "TAG" {
  default = "local"
}

variable "LATEST" {
  # CI sets "true" on main to also move the :latest tag.
  default = "false"
}

variable "PLATFORMS" {
  default = "linux/amd64,linux/arm64"
}

function "repo" {
  params = [name]
  result = REGISTRY == "" ? name : "${REGISTRY}/${name}"
}

# Always the TAG (commit SHA in CI); plus :latest when LATEST=true.
function "tags" {
  params = [name]
  result = LATEST == "true" ? ["${repo(name)}:${TAG}", "${repo(name)}:latest"] : ["${repo(name)}:${TAG}"]
}

group "default" {
  targets = ["dashboard", "trader", "backtester"]
}

target "_common" {
  context    = "."
  dockerfile = "Dockerfile"
  platforms  = split(",", PLATFORMS)
}

target "dashboard" {
  inherits = ["_common"]
  target   = "dashboard"
  tags     = tags("aria-dashboard")
}

target "trader" {
  inherits = ["_common"]
  target   = "trader"
  tags     = tags("aria-trader")
}

target "backtester" {
  inherits = ["_common"]
  target   = "backtester"
  tags     = tags("aria-backtester")
}
