#!/usr/bin/env bash
# Hosted CI only. Download distribution packages and extract, never install system-wide.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true && test "${RUNNER_ENVIRONMENT:-}" = github-hosted || { echo "Hosted runner required" >&2; exit 2; }
test "$(dpkg --print-architecture)" = amd64 || { echo "AMD64 runner required" >&2; exit 2; }
test -n "${RUNNER_TEMP:-}" && test -d "$RUNNER_TEMP" && test -n "${GITHUB_ENV:-}"
root="$(mktemp -d "$RUNNER_TEMP/apex-lavapipe.XXXXXXXX")"
mkdir -p "$root/lists/partial" "$root/archives/partial" "$root/prefix"
cat /etc/os-release
echo "Existing Vulkan manifests:"
ls -la /usr/share/vulkan/icd.d /etc/vulkan/icd.d 2>/dev/null || true
dpkg-query -W mesa-vulkan-drivers libvulkan1 2>/dev/null || true
cat > "$root/apt.conf" <<'APT'
#clear APT::Update::Pre-Invoke;
#clear APT::Update::Post-Invoke;
#clear APT::Update::Post-Invoke-Success;
#clear DPkg::Pre-Invoke;
#clear DPkg::Post-Invoke;
APT
opts=(-c "$root/apt.conf" -o "Dir::State::lists=$root/lists" -o "Dir::Cache::archives=$root/archives" -o "Dir::Cache::pkgcache=$root/pkgcache.bin" -o "Dir::Cache::srcpkgcache=$root/srcpkgcache.bin" -o Debug::NoLocking=true -o Acquire::Retries=0 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20)
timeout 120s apt-get "${opts[@]}" update
apt-cache "${opts[@]}" policy mesa-vulkan-drivers libvulkan1
timeout 120s apt-get "${opts[@]}" --download-only --reinstall --no-install-recommends -y install mesa-vulkan-drivers:amd64 libvulkan1:amd64
shopt -s nullglob
debs=("$root"/archives/*.deb)
test "${#debs[@]}" -gt 0
for deb in "${debs[@]}"; do
    dpkg-deb -f "$deb" Package Version Architecture
    sha256sum "$deb"
    dpkg-deb -x "$deb" "$root/prefix"
done
icds=("$root"/prefix/usr/share/vulkan/icd.d/lvp_icd*.json)
test "${#icds[@]}" = 1 || { echo "Expected one extracted Lavapipe ICD; found ${#icds[@]}" >&2; exit 2; }
lib="$root/prefix/usr/lib/x86_64-linux-gnu"
test -f "$lib/libvulkan_lvp.so"
test -f "$lib/libvulkan.so.1"
python3 - "${icds[0]}" "$lib/libvulkan_lvp.so" "$root/lvp.json" <<'PY'
import json, pathlib, sys
source, lib, output = map(pathlib.Path, sys.argv[1:])
data = json.loads(source.read_text())
assert pathlib.Path(data["ICD"]["library_path"]).name == "libvulkan_lvp.so"
data["ICD"]["library_path"] = str(lib)
output.write_text(json.dumps(data))
PY
export LD_LIBRARY_PATH="$lib:$root/prefix/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
ldd "$lib/libvulkan_lvp.so" | tee "$root/lvp-ldd.log"
if grep -q 'not found' "$root/lvp-ldd.log"; then exit 2; fi
ldd "$lib/libvulkan.so.1" | tee "$root/loader-ldd.log"
if grep -q 'not found' "$root/loader-ldd.log"; then exit 2; fi
printf 'VK_DRIVER_FILES=%s\nVK_ICD_FILENAMES=%s\nLD_LIBRARY_PATH=%s\n' "$root/lvp.json" "$root/lvp.json" "$LD_LIBRARY_PATH" >> "$GITHUB_ENV"
echo "APEX_LAVAPIPE_PREPARED (driver extraction only, not rendering proof)"
