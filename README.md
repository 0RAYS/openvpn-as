# openvpn-as

Unlimited OpenVPN Access Server docker image.

The build patches the bundled `pyovpn` package inside the official
`openvpn/openvpn-as` image, so the license/subscription concurrent-connection
checks no longer apply. Two separate checks are patched:

- the license check (`pyovpn.lic.uprop`), which allows 2 connections when
  unlicensed;
- the subscription check (`pyovpn.subscription.state`). The official Docker
  image ships a "Docker zero connections" subscription with `cc_limit=0`,
  which otherwise takes precedence over the license check.

The only remaining connection limit is OpenVPN's own `max-clients` option,
generated from `vpn.server.max_clients` (default `2048` per OpenVPN instance).
Change it with:

```bash
sacli ConfigPut --key vpn.server.max_clients --value 5000
```

The patch is applied at image build time to whichever `pyovpn-*.egg` the
upstream image ships, so it also works when the base image changes Python
version.
