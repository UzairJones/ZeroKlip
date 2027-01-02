"""Gets the Python packages that ZeroKlip's engine needs on a phone.

    python android/wheels.py                 for all three kinds of processor
    python android/wheels.py arm64-v8a       for only one
    python android/wheels.py plain           only those that are the same for every processor

Two of them are written in Rust: pydantic-core and bcrypt. Nobody publishes those for Android, so they are built here from the
sources on PyPI, in the versions that backend/requirements.txt names. The others are plain Python (requirements.txt). Every download
is checked against a SHA-256 that is written down here. The results go to android/wheels, where the Gradle build finds them. That
folder isn't in git.

Needs Python 3.11, Rust (rustup target add aarch64-linux-android armv7-linux-androideabi x86_64-linux-android) and the
Android NDK, 28 or newer, so the results also work on phones with 16 KB memory pages.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT, WORK = HERE / "wheels", HERE / "build" / "wheels"
MIN_SDK = 24
PYTHON = "3.11.17-0"      # the one in this version of Chaquopy

# kind of processor: (Rust's name, clang's name, bits, SHA-256 of Python for it)
ABIS = {
    "arm64-v8a": ("aarch64-linux-android", "aarch64-linux-android", 64, "399b58d04898f2c7d5f0044e141bdf3818552e538e5f36d06d7fe0bebc298582"),
    "armeabi-v7a": ("armv7-linux-androideabi", "armv7a-linux-androideabi", 32, "7516b90fcb8a5a2df70e5f9899aab7e63fa43efa0455c3ba7b846ae54d70ee2c"),
    "x86_64": ("x86_64-linux-android", "x86_64-linux-android", 64, "a479a9c74ca9e900f30b6089ffd23a10d74fe7a9f427d967bceddf8f3fe206f1"),
}
# name: (version, SHA-256 of the source, folder with Cargo.toml, name of the library, folder with the Python files, module in it)
PARTS = {
    "pydantic_core": ("2.50.5", "1e740886083ff95530d694e6a3f09ed914bcf92a496d16acd307c6c3484fc36d", ".", "_pydantic_core",
                      "python/pydantic_core", "_pydantic_core"),
    "bcrypt": ("5.1.0", "2af663381d5f8846b05b05b375ec6f86f6d483990f4b902e95cf287ed86a8e77", "src/_bcrypt", "bcrypt_rust",
               "src/bcrypt", "_bcrypt"),
}


def read(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as answer:
        return answer.read()


def fetch(url: str, sha256: str) -> Path:
    file = WORK / "downloads" / url.rsplit("/", 1)[1]
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(read(url))
    if hashlib.sha256(file.read_bytes()).hexdigest() != sha256:
        file.unlink()
        sys.exit(f"{file.name} is not the file it should be")
    return file


def newest_ndk() -> Path:
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    places = [Path(sdk)] if sdk else [Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk", Path.home() / "Android" / "Sdk",
                                      Path.home() / "Library" / "Android" / "sdk"]
    found = [folder for place in places for folder in place.glob("ndk/*") if (folder / "toolchains").is_dir()]
    if not found:
        sys.exit("The Android NDK isn't installed: sdkmanager \"ndk;30.0.16248370\"")
    return max(found, key=lambda folder: [int(n) for n in re.findall(r"\d+", folder.name)])


def unpack(name: str) -> Path:
    version, sha256, *_ = PARTS[name]
    file = fetch(f"https://files.pythonhosted.org/packages/source/{name[0]}/{name}/{name}-{version}.tar.gz", sha256)
    folder = WORK / "source"
    shutil.rmtree(folder / f"{name}-{version}", ignore_errors=True)
    with tarfile.open(file) as archive:
        archive.extractall(folder, filter="data")
    return folder / f"{name}-{version}"


def python_for(abi: str) -> Path:
    """Python itself for this kind of processor, which the parts are linked with."""
    file = fetch(f"https://repo1.maven.org/maven2/com/chaquo/python/target/{PYTHON}/target-{PYTHON}-{abi}.zip", ABIS[abi][3])
    folder = WORK / "python" / abi
    with zipfile.ZipFile(file) as archive:
        name = f"jniLibs/{abi}/libpython3.11.so"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "libpython3.11.so").write_bytes(archive.read(name))
    return folder


def build(name: str, source: Path, abi: str, ndk: Path) -> Path:
    rust, clang, bits, _ = ABIS[abi]
    _, _, crate, library, _, _ = PARTS[name]
    config = WORK / "python" / abi / "pyo3.txt"
    config.write_text("\n".join([
        "implementation=CPython", "version=3.11", "shared=true", "abi3=false", "lib_name=python3.11",
        f"lib_dir={config.parent}", f"pointer_width={bits}", "build_flags=", "suppress_build_script_link_lines=false"]) + "\n")
    tools = next((ndk / "toolchains" / "llvm" / "prebuilt").iterdir()) / "bin"
    exe = ".exe" if os.name == "nt" else ""
    upper = rust.upper().replace("-", "_")
    flags = [f"-Clink-arg=--target={clang}{MIN_SDK}", "-Clink-arg=-Wl,-z,max-page-size=16384", "-Cstrip=symbols",
             f"--remap-path-prefix={source}={name}", f"--remap-path-prefix={cargo_home()}=cargo"]
    environment = {**os.environ, "PYO3_CONFIG_FILE": str(config), f"CARGO_TARGET_{upper}_LINKER": str(tools / f"clang{exe}"),
                   "CARGO_ENCODED_RUSTFLAGS": "\x1f".join(flags), "CARGO_TARGET_DIR": str(WORK / "target" / name)}
    subprocess.run(["cargo", "build", "--release", "--locked", "--lib", "--target", rust], cwd=source / crate, env=environment, check=True)
    return WORK / "target" / name / rust / "release" / f"lib{library}.so"


def cargo_home() -> Path:
    return Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")


def pack(name: str, source: Path, library: Path, abi: str) -> Path:
    version, _, _, _, files, module = PARTS[name]
    return wheel(name, version, f"cp311-cp311-android_{MIN_SDK}_{abi.replace('-', '_')}", source, source / files, {f"{name}/{module}.so": library.read_bytes()})


def wheel(name: str, version: str, tag: str, source: Path, files: Path, more: dict[str, bytes]) -> Path:
    """Packs the Python files of a package, and what was built for it."""
    info, contents = f"{name}-{version}.dist-info", {}
    for file in sorted(files.rglob("*")):
        if file.is_file() and file.suffix in (".py", ".typed"):
            contents[f"{name}/{file.relative_to(files).as_posix()}"] = file.read_bytes()
    contents |= more
    contents[f"{info}/METADATA"] = (source / "PKG-INFO").read_bytes()
    licence = next(file for file in sorted(source.iterdir()) if file.name.startswith("LICENSE"))
    contents[f"{info}/licenses/{licence.name}"] = licence.read_bytes()
    contents[f"{info}/WHEEL"] = f"Wheel-Version: 1.0\nGenerator: ZeroKlip\nRoot-Is-Purelib: {'false' if more else 'true'}\nTag: {tag}\n".encode()
    record = io.StringIO()
    for path, data in contents.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        record.write(f"{path},sha256={digest},{len(data)}\n")
    contents[f"{info}/RECORD"] = f"{record.getvalue()}{info}/RECORD,,\n".encode()
    OUT.mkdir(exist_ok=True)
    made = OUT / f"{name}-{version}-{tag}.whl"
    with zipfile.ZipFile(made, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, data in contents.items():
            archive.writestr(zipfile.ZipInfo(path, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    return made


def plain() -> None:
    """The packages that are plain Python, as PyPI has them. MarkupSafe has none of those, so its Python files are packed here."""
    for name, version, sha256 in re.findall(r"(?m)^([\w.-]+)==([\w.]+) --hash=sha256:(\w{64})$", (HERE / "requirements.txt").read_text(encoding="utf-8")):
        known = json.loads(read(f"https://pypi.org/pypi/{name}/{version}/json"))["urls"]
        file = fetch(next((entry["url"] for entry in known if entry["digests"]["sha256"] == sha256), None) or sys.exit(f"PyPI has another {name} {version}"), sha256)
        OUT.mkdir(exist_ok=True)
        if file.suffix == ".whl":
            shutil.copy2(file, OUT / file.name)
        else:
            with tarfile.open(file) as archive:
                archive.extractall(WORK / "source", filter="data")
            package = name.lower()
            source = WORK / "source" / f"{package}-{version}"
            wheel(package, version, "py3-none-any", source, source / "src" / package, {})
        print(f"{name} {version}")


def licences() -> None:
    """The licences of all packages in one file, which the app shows."""
    texts = {}
    for file in sorted(OUT.glob("*.whl")):
        name, version = file.name.split("-")[:2]
        with zipfile.ZipFile(file) as archive:
            texts[name] = f"{name} {version}\n\n" + "\n\n".join(
                archive.read(entry).decode("utf-8", "replace").strip() for entry in sorted(archive.namelist()) if "dist-info/licenses/" in entry and "AUTHORS" not in entry)
    line = "\n\n" + "-" * 60 + "\n\n"
    (OUT / "licences-engine.txt").write_text(line.join(texts.values()) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    plain()
    wanted = [] if sys.argv[1:] == ["plain"] else sys.argv[1:] or list(ABIS)
    if unknown := [abi for abi in wanted if abi not in ABIS]:
        sys.exit(f"Unknown: {', '.join(unknown)}. Choose from {', '.join(ABIS)}")
    if not wanted:
        return licences()
    ndk = newest_ndk()
    sources = {name: unpack(name) for name in PARTS}
    for abi in wanted:
        python_for(abi)
        for name, source in sources.items():
            made = pack(name, source, build(name, source, abi, ndk), abi)
            print(f"{made.name}: {made.stat().st_size:,} bytes")
    licences()


if __name__ == "__main__":
    main()
