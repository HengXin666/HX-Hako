#!/usr/bin/env bash
# Builds dist/HX-Hako-<version>-<arch>.AppImage and dist/SHA256SUMS (under gui/):
#   the Qt GUI (Release), Qt deployed by linuxdeploy + linuxdeploy-plugin-qt, the hako python package
#   (../hako) in usr/share/hx-hako, packed by appimagetool. Tools are pinned and sha256-checked.
# python3 is not bundled: the GUI runs `python3 -m hako` with the system interpreter; hx-git-db is
# bundled with hako, and PYTHONPYCACHEPREFIX (set by the GUI) keeps the bytecode in ~/.cache.
#
# Environment:
#   HAKO_APPIMAGE_ARCH   x86_64 (default, the released asset) or aarch64 (local experiments only)
#   HAKO_EXPECT_VERSION  fail unless project(VERSION) in gui/CMakeLists.txt equals this (CI: from the tag)
#   BUILD_DIR, DIST_DIR  default gui/build/appimage and gui/dist
#   HAKO_APPIMAGE_TOOLS  cache dir for the downloaded tools (default $BUILD_DIR/tools)
#   QMAKE                qmake of the Qt to deploy (default: $QT_ROOT_DIR/bin/qmake, qmake6 or qmake)
#   HXUI_GIT             HX-UI-Qt git URL (default: derived from origin by CMake)
#   FETCHCONTENT_SOURCE_DIR_HXUIQT  build against a local HX-UI-Qt checkout
set -euo pipefail

HXGITDB_VERSION="0.2.0" # bundled next to hako in usr/share/hx-hako (pyproject: hx-git-db>=0.2)

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
GUI="$(cd -- "${HERE}/.." && pwd)"
ROOT="$(cd -- "${GUI}/.." && pwd)"

# pins (same releases as hx-pxy's bundle.lock)
LINUXDEPLOY_VERSION=1-alpha-20251107-1
LINUXDEPLOY_SHA256_x86_64=c20cd71e3a4e3b80c3483cef793cda3f4e990aca14014d23c544ca3ce1270b4d
LINUXDEPLOY_SHA256_aarch64=620095110d693282b8ebeb244a95b5e911cf8f65f76c88b4b47d16ae6346fcff
LINUXDEPLOY_QT_VERSION=1-alpha-20250213-1
LINUXDEPLOY_QT_SHA256_x86_64=15106be885c1c48a021198e7e1e9a48ce9d02a86dd0a1848f00bdbf3c1c92724
LINUXDEPLOY_QT_SHA256_aarch64=bf1c24aff6d749b5cf423afad6f15abd4440f81dec1aab95706b25f6667cdcf1
APPIMAGETOOL_VERSION=1.9.1
APPIMAGETOOL_SHA256_x86_64=ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0
APPIMAGETOOL_SHA256_aarch64=f0837e7448a0c1e4e650a93bb3e85802546e60654ef287576f46c71c126a9158

ARCH="${HAKO_APPIMAGE_ARCH:-x86_64}"
case "${ARCH}" in x86_64 | aarch64) ;; *) echo "unsupported HAKO_APPIMAGE_ARCH=${ARCH}" >&2; exit 2 ;; esac
BUILD_DIR="${BUILD_DIR:-${GUI}/build/appimage}"
DIST_DIR="${DIST_DIR:-${GUI}/dist}"
TOOLS="${HAKO_APPIMAGE_TOOLS:-${BUILD_DIR}/tools}"
APPDIR="${BUILD_DIR}/AppDir"

log() { printf '\033[1m==> %s\033[0m\n' "$*"; }
die() { echo "error: $*" >&2; exit 1; }
pick() { local name="$1_${ARCH}"; printf '%s' "${!name}"; }

VERSION="$(sed -nE 's/^project\(hx-hako-gui VERSION ([0-9]+\.[0-9]+\.[0-9]+[^ )]*).*/\1/p' "${GUI}/CMakeLists.txt")"
[[ -n "${VERSION}" ]] || die "could not read project(VERSION) from gui/CMakeLists.txt"
if [[ -n "${HAKO_EXPECT_VERSION:-}" && "${HAKO_EXPECT_VERSION}" != "${VERSION}" ]]; then
    die "version mismatch: expected ${HAKO_EXPECT_VERSION}, gui/CMakeLists.txt says ${VERSION}"
fi
OUTPUT_NAME="HX-Hako-${VERSION}-${ARCH}.AppImage"

# fetch <url> <sha256> <dest>: download once into the tools cache, always verify
fetch() {
    local url="$1" sum="$2" dest="$3"
    if [[ ! -f "${dest}" ]] || ! echo "${sum}  ${dest}" | sha256sum -c --status; then
        log "download ${url}"
        curl --fail --silent --show-error --location --retry 3 --output "${dest}.tmp" "${url}"
        mv "${dest}.tmp" "${dest}"
    fi
    echo "${sum}  ${dest}" | sha256sum -c --quiet || die "sha256 mismatch for ${url}"
}

find_qmake() {
    if [[ -n "${QMAKE:-}" ]]; then printf '%s' "${QMAKE}"; return; fi
    if [[ -n "${QT_ROOT_DIR:-}" && -x "${QT_ROOT_DIR}/bin/qmake" ]]; then printf '%s' "${QT_ROOT_DIR}/bin/qmake"; return; fi
    command -v qmake6 || command -v qmake || die "no qmake found; set QMAKE or QT_ROOT_DIR"
}

# wayland needs xdg-shell and friends, which linuxdeploy-plugin-qt does not deploy (see hx-pxy)
deploy_wayland_integrations() {
    local plugdir="$1" qtlibs="$2" dir lib
    [[ -f "${APPDIR}/usr/plugins/platforms/libqwayland-egl.so" ]] || return 0
    for dir in wayland-shell-integration wayland-graphics-integration-client wayland-decoration-client; do
        [[ -d "${plugdir}/${dir}" ]] || continue
        mkdir -p "${APPDIR}/usr/plugins/${dir}"
        cp -L "${plugdir}/${dir}"/*.so "${APPDIR}/usr/plugins/${dir}/"
        patchelf --set-rpath '$ORIGIN/../../lib' "${APPDIR}/usr/plugins/${dir}"/*.so
    done
    for lib in libQt6WaylandEglClientHwIntegration.so.6 libQt6WlShellIntegration.so.6; do
        [[ -e "${qtlibs}/${lib}" && ! -e "${APPDIR}/usr/lib/${lib}" ]] || continue
        cp -L "${qtlibs}/${lib}" "${APPDIR}/usr/lib/"
        patchelf --set-rpath '$ORIGIN' "${APPDIR}/usr/lib/${lib}"
    done
}

main() {
    mkdir -p "${BUILD_DIR}" "${DIST_DIR}" "${TOOLS}"
    rm -rf "${APPDIR}"

    log "linuxdeploy ${LINUXDEPLOY_VERSION}, plugin-qt ${LINUXDEPLOY_QT_VERSION}, appimagetool ${APPIMAGETOOL_VERSION}"
    local ld="${TOOLS}/linuxdeploy-${ARCH}.AppImage" ldqt="${TOOLS}/linuxdeploy-plugin-qt-${ARCH}.AppImage"
    local ait="${TOOLS}/appimagetool-${ARCH}.AppImage"
    fetch "https://github.com/linuxdeploy/linuxdeploy/releases/download/${LINUXDEPLOY_VERSION}/linuxdeploy-${ARCH}.AppImage" \
        "$(pick LINUXDEPLOY_SHA256)" "${ld}"
    fetch "https://github.com/linuxdeploy/linuxdeploy-plugin-qt/releases/download/${LINUXDEPLOY_QT_VERSION}/linuxdeploy-plugin-qt-${ARCH}.AppImage" \
        "$(pick LINUXDEPLOY_QT_SHA256)" "${ldqt}"
    fetch "https://github.com/AppImage/appimagetool/releases/download/${APPIMAGETOOL_VERSION}/appimagetool-${ARCH}.AppImage" \
        "$(pick APPIMAGETOOL_SHA256)" "${ait}"
    chmod +x "${ld}" "${ldqt}" "${ait}"

    log "Qt GUI ${VERSION} (Release)"
    local qmake qt_prefix
    qmake="$(find_qmake)"
    qt_prefix="$("${qmake}" -query QT_INSTALL_PREFIX)"
    cmake -S "${GUI}" -B "${BUILD_DIR}/qt" -G Ninja -DCMAKE_BUILD_TYPE=Release -DHAKO_GUI_TESTS=OFF \
        -DCMAKE_INSTALL_PREFIX=/usr -DCMAKE_PREFIX_PATH="${qt_prefix}" \
        ${HXUI_GIT:+-DHXUI_GIT="${HXUI_GIT}"} \
        ${FETCHCONTENT_SOURCE_DIR_HXUIQT:+-DFETCHCONTENT_SOURCE_DIR_HXUIQT="${FETCHCONTENT_SOURCE_DIR_HXUIQT}"}
    cmake --build "${BUILD_DIR}/qt"
    DESTDIR="${APPDIR}" cmake --install "${BUILD_DIR}/qt"

    log "AppDir: hako python package"
    mkdir -p "${APPDIR}/usr/share/hx-hako"
    cp -r "${ROOT}/hako" "${APPDIR}/usr/share/hx-hako/hako"
    # the system python (Arch: no pip --user) has no hx-git-db; without it every capture from a
    # desktop-launched GUI fails. Pure python, so the wheel works with any python3 >= 3.12
    python3 -m pip install --quiet --no-deps --no-compile --disable-pip-version-check \
        --target "${APPDIR}/usr/share/hx-hako" "hx-git-db==${HXGITDB_VERSION}"
    find "${APPDIR}/usr/share/hx-hako" -name __pycache__ -prune -exec rm -rf {} +
    echo "hx-hako ${VERSION} $(git -C "${ROOT}" describe --always --dirty 2>/dev/null || echo unknown)" \
        > "${APPDIR}/usr/share/hx-hako/bundle.txt"

    log "linuxdeploy (Qt plugins, QML from gui/qml and HX-UI-Qt)"
    local platforms="" plugdir hxui_qml
    plugdir="$("${qmake}" -query QT_INSTALL_PLUGINS)"
    for p in libqwayland-egl.so libqwayland-generic.so libqoffscreen.so; do
        [[ -f "${plugdir}/platforms/${p}" ]] && platforms="${platforms:+${platforms};}${p}"
    done
    hxui_qml="${FETCHCONTENT_SOURCE_DIR_HXUIQT:-${BUILD_DIR}/qt/_deps/hxuiqt-src}/src/qml"
    (
        cd "${BUILD_DIR}"
        export APPIMAGE_EXTRACT_AND_RUN=1 # CI runners have no FUSE
        export ARCH VERSION QMAKE="${qmake}"
        # HX-UI-Qt is linked statically; scan its QML too so the Qt modules it imports get deployed
        export QML_SOURCES_PATHS="${GUI}/qml:${hxui_qml}"
        export EXTRA_PLATFORM_PLUGINS="${platforms}"
        export LD_LIBRARY_PATH="$("${qmake}" -query QT_INSTALL_LIBS)${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
        export PATH="${TOOLS}:${PATH}"
        ln -sf "${ldqt}" "${TOOLS}/linuxdeploy-plugin-qt"
        "${ld}" --appdir "${APPDIR}" \
            --executable "${APPDIR}/usr/bin/hx-hako" \
            --desktop-file "${HERE}/hx-hako.desktop" \
            --icon-file "${GUI}/assets/hx-hako.png" \
            --custom-apprun "${HERE}/AppRun" \
            --plugin qt
    )
    deploy_wayland_integrations "${plugdir}" "$("${qmake}" -query QT_INSTALL_LIBS)"
    rm -f "${APPDIR}/hx-hako.png" "${APPDIR}/.DirIcon"
    cp "${GUI}/assets/hx-hako.png" "${APPDIR}/hx-hako.png"
    ln -s hx-hako.png "${APPDIR}/.DirIcon"

    log "appimagetool -> ${OUTPUT_NAME}"
    APPIMAGE_EXTRACT_AND_RUN=1 ARCH="${ARCH}" "${ait}" --no-appstream "${APPDIR}" "${BUILD_DIR}/${OUTPUT_NAME}"
    mv -f "${BUILD_DIR}/${OUTPUT_NAME}" "${DIST_DIR}/${OUTPUT_NAME}"
    (cd "${DIST_DIR}" && sha256sum "${OUTPUT_NAME}" > SHA256SUMS)
    log "done: ${DIST_DIR}/${OUTPUT_NAME}"
    cat "${DIST_DIR}/SHA256SUMS"
}

main "$@"
