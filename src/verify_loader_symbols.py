#!/usr/bin/env python3
"""Verify every undefined symbol of the ZV-1 loader against the firmware libraries.

Usage: verify_loader_symbols.py LOADER_SO FW_LIB_DIR

For each undefined dynamic symbol of LOADER_SO this checks, using the
.gnu.version_r (verneed) table, which file the version requirement is
attributed to, then confirms that the firmware library carrying that SONAME
actually defines the symbol at exactly that version. Weak undefined symbols
without a version (the crtbegin _ITM_* / __gmon_start__ references) are
allowed to be absent -- the dynamic linker resolves them to 0 -- but their
absence is reported, not hidden. Also checks that every DT_NEEDED SONAME
exists in FW_LIB_DIR and prints the float-ABI attributes of the loader vs
the firmware libc/libpthread for eyeball comparison.

Exit status is non-zero if any non-weak symbol or DT_NEEDED cannot be
satisfied by the firmware libraries. Pure offline readelf parsing; the
camera is never involved.
"""
import re
import subprocess
import sys
from pathlib import Path

READELF = "arm-linux-gnueabi-readelf"


def readelf(*args):
    return subprocess.run([READELF, *args], capture_output=True, text=True,
                          check=True).stdout


def soname(path):
    m = re.search(r"\(SONAME\).*\[(.*?)\]", readelf("-d", str(path)))
    return m.group(1) if m else None


def defined_symbols(path):
    """name -> list of (full_name_with_version, bind) for defined dynsyms."""
    out = {}
    for line in readelf("--dyn-syms", "-W", str(path)).splitlines():
        m = re.search(r"\d+:\s+[0-9a-f]+\s+\d+\s+\S+\s+(\S+)\s+\S+\s+(\S+)\s+(\S+)",
                      line)
        if m and m.group(2) != "UND":
            out.setdefault(m.group(3).split("@")[0], []).append((m.group(3), m.group(1)))
    return out


def undefined_symbols(path):
    """list of (name, version_or_None, verneed_index_or_None, bind)."""
    out = []
    for line in readelf("--dyn-syms", "-W", str(path)).splitlines():
        m = re.search(r"\d+:\s+[0-9a-f]+\s+\d+\s+\S+\s+(\S+)\s+\S+\s+UND\s+"
                      r"(\S+(?:\s+\(\d+\))?)\s*$", line)
        if not m or m.group(2) == "":
            continue
        bind, full = m.group(1), m.group(2)
        vm = re.match(r"(.*?)@([^@\s]+)(?:\s+\((\d+)\))?$", full)
        if vm:
            out.append((vm.group(1), vm.group(2),
                        int(vm.group(3)) if vm.group(3) else None, bind))
        else:
            out.append((full, None, None, bind))
    return out


def verneed_map(path):
    """verneed version index -> (file, version_name)."""
    out = {}
    cur_file = None
    for line in readelf("-V", str(path)).splitlines():
        fm = re.search(r"File:\s+(\S+)\s+Cnt:", line)
        if fm:
            cur_file = fm.group(1)
            continue
        vm = re.search(r"Name:\s+(\S+)\s+Flags:.*Version:\s+(\d+)", line)
        if vm and cur_file:
            out[int(vm.group(2))] = (cur_file, vm.group(1))
    return out


def needed(path):
    return re.findall(r"\(NEEDED\).*\[(.*?)\]", readelf("-d", str(path)))


def float_abi(path):
    attrs = readelf("-A", str(path))
    flags = re.search(r"Flags:\s+(0x[0-9a-f]+)", readelf("-h", str(path)))
    def tag(name):
        m = re.search(rf"{name}:\s+(.*)", attrs)
        return m.group(1).strip() if m else "(absent)"
    return {
        "e_flags": flags.group(1) if flags else "?",
        "Tag_FP_arch": tag("Tag_FP_arch"),
        "Tag_ABI_VFP_args": tag("Tag_ABI_VFP_args"),
        "Tag_ABI_HardFP_use": tag("Tag_ABI_HardFP_use"),
    }


def main():
    loader, fw_dir = Path(sys.argv[1]), Path(sys.argv[2])
    fw_by_soname = {}
    for f in sorted(fw_dir.glob("*.so*")):
        if f.is_file():
            s = soname(f)
            if s:
                fw_by_soname[s] = f
    print(f"loader: {loader}")
    print(f"firmware lib dir: {fw_dir}")
    print(f"firmware SONAMEs: {sorted(fw_by_soname)}")

    failures = []

    print("\n== DT_NEEDED ==")
    for n in needed(loader):
        ok = n in fw_by_soname
        print(f"  {'OK  ' if ok else 'FAIL'} {n}"
              + (f" -> {fw_by_soname[n].name}" if ok else " (not in firmware lib dir)"))
        if not ok:
            failures.append(f"DT_NEEDED {n} not provided by firmware")

    vmap = verneed_map(loader)
    defined_cache = {}
    undef = undefined_symbols(loader)
    print(f"\n== undefined symbols ({len(undef)}) ==")
    n_ok = n_weak_absent = 0
    for name, version, vidx, bind in undef:
        if version is None:
            # Unversioned: only acceptable for weak refs (resolve to 0).
            providers = [s for s, f in fw_by_soname.items()
                         if name in defined_symbols(f)]
            if bind == "WEAK":
                n_weak_absent += 1
                print(f"  WEAK {name} (no version; firmware providers: "
                      f"{providers or 'none -- resolves to 0, by design for crt refs'})")
            else:
                print(f"  FAIL {name} (unversioned, bind={bind})")
                failures.append(f"{name}: unversioned non-weak undefined")
            continue
        file, vname = vmap.get(vidx, (None, None))
        if vname != version:
            print(f"  FAIL {name}@{version}: verneed index {vidx} maps to "
                  f"{file}/{vname}, inconsistent")
            failures.append(f"{name}@{version}: verneed mapping inconsistent")
            continue
        fw_file = fw_by_soname.get(file)
        if fw_file is None:
            print(f"  FAIL {name}@{version}: verneed file {file} not in firmware")
            failures.append(f"{name}@{version}: {file} not in firmware")
            continue
        if file not in defined_cache:
            defined_cache[file] = defined_symbols(fw_file)
        hits = [full for full, _ in defined_cache[file].get(name, [])
                if full in (f"{name}@@{version}", f"{name}@{version}")]
        if hits:
            n_ok += 1
            print(f"  OK   {name}@{version}  [{file} -> {fw_file.name}: {hits[0]}]")
        else:
            have = defined_cache[file].get(name, [])
            print(f"  FAIL {name}@{version}  [{file} -> {fw_file.name}: "
                  f"defines {have or 'nothing with this name'}]")
            failures.append(f"{name}@{version} not defined by {fw_file.name}")

    print("\n== float ABI ==")
    for label, p in [("loader", loader),
                     ("fw libc", fw_by_soname.get("libc.so.6")),
                     ("fw libpthread", fw_by_soname.get("libpthread.so.0"))]:
        if p:
            print(f"  {label:14s} {float_abi(p)}")
    print("  note: Tag_ABI_VFP_args absent everywhere = base PCS (softfp) "
          "argument passing; e_flags float bits differ (modern toolchain sets "
          "EF_ARM_ABI_FLOAT_SOFT=0x200, firmware toolchain left both float "
          "bits 0) -- see docs/DESIGN.md (Old-glibc Binary Compatibility).")

    print(f"\nsummary: {len(undef)} undefined, {n_ok} version-verified OK, "
          f"{n_weak_absent} weak-unversioned, {len(failures)} failures")
    if failures:
        print("FAILURES:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("ALL SYMBOL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
