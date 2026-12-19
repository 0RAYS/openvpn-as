ARG BASE_IMAGE=openvpn/openvpn-as:latest
FROM ${BASE_IMAGE}

# Patch the pyovpn egg that is bundled in the base image at build time.
# This is Python-version agnostic: the upstream image's egg filename changes
# with its Python version (currently pyovpn-2.0-py3.14.egg).
COPY patch_pyovpn.py /tmp/patch_pyovpn.py
RUN python3 /tmp/patch_pyovpn.py \
 && rm -f /tmp/patch_pyovpn.py
