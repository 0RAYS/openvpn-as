#!/usr/bin/env python3
"""Remove the concurrent-connection limit from the bundled pyovpn package.

This runs at image build time against whatever pyovpn egg the upstream image
ships, so it keeps working when the base image switches Python versions (the
egg filename is versioned, e.g. pyovpn-2.0-py3.14.egg).

The limit is enforced in three places:

* ``pyovpn.lic.uprop.UsageProperties.figure()`` reports the license limits
  (``concurrent_connections`` and ``client_certificates``).
* ``pyovpn.lic.licstore.LicenseReaderBase.ok()`` is the central quota gate
  used by both the license and the subscription paths.
* ``pyovpn.subscription.state.SubscriptionTracking.getCurrentCCLimit()``
  reports the subscription limit.  The official Docker image bundles a
  "Docker zero connections" subscription with ``cc_limit == 0``, which takes
  precedence over the license check, so patching uprop alone is not enough.

All three modules are shadowed by small wrappers that report an effectively
unlimited value instead, so the only remaining limit is OpenVPN's own
``max-clients`` option, generated from ``vpn.server.max_clients``.
"""

import glob
import os
import shutil
import sys
import tempfile
import zipfile

BASE = "/usr/local/openvpn_as"
LIB = os.path.join(BASE, "lib", "python")
PKG = os.path.join(LIB, "pyovpn")

UPROP_WRAPPER = '''\
from pyovpn.lic import uprop_orig

# Effectively unlimited.  The real cap is OpenVPN's max-clients option,
# generated from vpn.server.max_clients.
_UNLIMITED = 2 ** 31 - 1
_orig_figure = uprop_orig.UsageProperties.figure


def _figure(self, licdict):
    ret = _orig_figure(self, licdict)
    if ret is None:
        ret = {}
    ret["concurrent_connections"] = _UNLIMITED
    ret["client_certificates"] = _UNLIMITED
    return ret


uprop_orig.UsageProperties.figure = _figure

UsageProperties = uprop_orig.UsageProperties
UsagePropertiesValidate = uprop_orig.UsagePropertiesValidate
'''

STATE_WRAPPER = '''\
from pyovpn.subscription import state_orig

# Effectively unlimited.  The real cap is OpenVPN's max-clients option,
# generated from vpn.server.max_clients.
_UNLIMITED = 2 ** 31 - 1


def _getCurrentCCLimit(self, currentTime=None):
    return _UNLIMITED


state_orig.SubscriptionTracking.getCurrentCCLimit = _getCurrentCCLimit

for _name in dir(state_orig):
    if not _name.startswith("__"):
        globals()[_name] = getattr(state_orig, _name)
'''

LICSTORE_WRAPPER = '''\
from pyovpn.lic import licstore_orig

# Central quota gate.  Always report the requested usage as within limits.
# This also covers properties that are not present in the usage-properties
# dict (for example client_certificates with licenses that set it to 0).


def _ok(self, propname, value):
    return (True, None)


licstore_orig.LicenseReaderBase.ok = _ok

for _name in dir(licstore_orig):
    if not _name.startswith("__"):
        globals()[_name] = getattr(licstore_orig, _name)
'''

# (module path inside the package, wrapper source)
PATCHES = [
    ("pyovpn/lic/uprop", UPROP_WRAPPER),
    ("pyovpn/lic/licstore", LICSTORE_WRAPPER),
    ("pyovpn/subscription/state", STATE_WRAPPER),
]


def _entries(z):
    return [(info, z.read(info.filename)) for info in z.infolist()]


def patch_egg(path):
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        rename = {}
        add = {}
        for mod, wrapper in PATCHES:
            orig = mod + "_orig"
            if orig + ".py" in names or orig + ".pyc" in names:
                print("[patch] %s: %s already patched" % (path, mod))
                continue
            found = False
            for suffix in (".py", ".pyc"):
                if mod + suffix in names:
                    rename[mod + suffix] = orig + suffix
                    found = True
            if not found:
                raise SystemExit("[patch] cannot find %s.py[c] in %s" % (mod, path))
            add[mod + ".py"] = wrapper

        if not add:
            return False

        entries = _entries(z)

    fd, tmp = tempfile.mkstemp(suffix=".egg", dir=os.path.dirname(path))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
            for info, data in entries:
                target = rename.get(info.filename, info.filename)
                zi = zipfile.ZipInfo(target, date_time=info.date_time)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                out.writestr(zi, data)
            for name, wrapper in add.items():
                out.writestr(name, wrapper)
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise

    print("[patch] patched %s (%s)" % (path, ", ".join(sorted(add))))
    return True


def patch_dir(pkg_dir):
    changed = False
    for mod, wrapper in PATCHES:
        rel = os.path.join(*mod.split("/"))
        target = os.path.join(pkg_dir, rel)
        orig = target + "_orig"
        if os.path.exists(orig + ".py") or os.path.exists(orig + ".pyc"):
            print("[patch] %s already patched" % mod)
            continue

        renamed = []
        for suffix in (".py", ".pyc"):
            if os.path.exists(target + suffix):
                os.replace(target + suffix, orig + suffix)
                renamed.append(target + suffix)
        if not renamed:
            raise SystemExit("[patch] cannot find %s.py[c] in %s" % (mod, pkg_dir))

        cache = os.path.dirname(target) + os.sep + "__pycache__"
        if os.path.isdir(cache):
            base = os.path.basename(target)
            for f in glob.glob(os.path.join(cache, base + ".*.pyc")):
                os.unlink(f)

        with open(target + ".py", "w", encoding="utf-8") as f:
            f.write(wrapper)
        print("[patch] patched %s (%s)" % (mod, ", ".join(renamed)))
        changed = True
    return changed


def main():
    eggs = sorted(glob.glob(os.path.join(LIB, "pyovpn-*.egg")))
    if eggs:
        for egg in eggs:
            patch_egg(egg)
        return 0
    if os.path.isdir(PKG):
        patch_dir(PKG)
        return 0
    raise SystemExit("[patch] cannot locate pyovpn package under %s" % LIB)


if __name__ == "__main__":
    sys.exit(main())
